#!/usr/bin/env python3
"""
event_parser.py — PermiNexus 事件感知与意图解析引擎

将自然语言业务事件解析为结构化治理任务 JSON，
供 identity-twin / risk-intel / approval-orchestrator 消费。

用法:
    # 单条事件解析
    python event_parser.py "财务部刘工申请 APPROVE_PAYMENT 权限，因为他要处理供应商付款审批"

    # 从文件批量解析
    python event_parser.py --file events.json

    # 指定输出文件
    python event_parser.py "..." --output result.json

输出 JSON 结构:
    {
      "event_type": "PERMISSION_REQUEST | TRANSFER | OFFBOARDING | JIT_REVOKE | INHERIT",
      "subject": "员工标识",
      "target_role": "目标岗位/角色",
      "action": "GRANT | REVOKE | RETAIN | DEMOTE | APPROVE",
      "resource": ["权限列表"],
      "context": {
        "source_dept": "来源部门",
        "target_dept": "目标部门",
        "requested_permissions": [...],
        "trigger": "触发描述",
        "priority": "高/中/低",
        "pending_actions": ["GRANT", "REVOKE"]  // 转岗等复合场景
      },
      "request_id": "唯一批次号",
      "events": [...]  // 复合事件时拆分多个治理任务
    }
"""

import re
import json
import uuid
import sys
import os
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple

# ============================================================
# 权限敏感性映射 (用于自动判定优先级)
# ============================================================
PERMISSION_SENSITIVITY = {
    # L4 高敏感 → 优先级 "高"
    "prod_admin": "高", "PROD_ADMIN": "高",
    "pay_write": "高",  "PAY_WRITE": "高",
    "ledger_write": "高", "LEDGER_WRITE": "高",
    "sec_audit": "高", "SEC_AUDIT": "高",
    "policy_write": "高", "POLICY_WRITE": "高",
    "user_admin": "高", "USER_ADMIN": "高",
    "PAY_CORE_ROLE": "高", "pay_core_role": "高",
    "SEC_ROLE": "高", "sec_role": "高",
    # L3 敏感 → 优先级 "中"
    "salary_read": "中", "SALARY_READ": "中",
    "hradmin_basic": "中", "HRADMIN_BASIC": "中",
    "finance_read": "中", "FINANCE_READ": "中",
    "invoice_create": "中", "INVOICE_CREATE": "中",
    "FIN_ROLE": "中", "fin_role": "中",
    "SALARY_ROLE": "中", "salary_role": "中",
    "APPROVE_PAYMENT": "中", "approve_payment": "中",
    # L2 内部 → 优先级 "低"
    "bi_analyst": "低", "BI_ANALYST": "低",
    "dashboard_readonly": "低", "DASHBOARD_READONLY": "低",
    "repo_read": "低", "REPO_READ": "低",
    "ci_read": "低", "CI_READ": "低",
    "DEV_ROLE": "低", "dev_role": "低",
    "BI_ROLE": "低", "bi_role": "低",
}

# ============================================================
# 已知部门/组织单元名称
# ============================================================
KNOWN_DEPTS = [
    "财务部", "研发部", "研发A组", "研发B组", "销售部", "人力资源部",
    "安全委员会", "支付核心组", "运维部", "法务部", "市场部", "产品部",
]

# ============================================================
# 权限关键词 (大写 + 中文)
# ============================================================
PERMISSION_KEYWORDS = [
    # 英文权限标识
    "APPROVE_PAYMENT", "PAY_WRITE", "PAY_READ", "LEDGER_WRITE",
    "PROD_ADMIN", "REPO_WRITE", "REPO_READ", "CI_READ", "CI_WRITE",
    "BI_ANALYST", "DASHBOARD_READONLY", "FINANCE_READ", "INVOICE_CREATE",
    "SEC_AUDIT", "POLICY_WRITE", "USER_ADMIN", "SALARY_READ",
    "HRADMIN_BASIC", "DEV_ROLE", "PAY_CORE_ROLE", "FIN_ROLE",
    "SEC_ROLE", "BI_ROLE", "SALARY_ROLE",
    # 中文权限关键词
    "付款审批", "付款执行", "供应商修改", "银行账户修改",
    "生产管理", "代码写入", "代码只读", "数据导出",
    "权限管理", "审计日志", "薪酬查看", "薪酬修改",
    "创建供应商",
]

# ============================================================
# 角色名称映射
# ============================================================
ROLE_NAMES = [
    "DEV_ROLE", "PAY_CORE_ROLE", "FIN_ROLE", "SEC_ROLE",
    "SALARY_ROLE", "BI_ROLE",
]


class EventParser:
    """事件感知与意图解析器"""

    def __init__(self):
        self._compile_patterns()

    def _compile_patterns(self):
        """预编译正则模式"""
        # 事件类型判定
        self.type_patterns = {
            "PERMISSION_REQUEST": re.compile(
                r"(申请|请求|需要|开通|获取|授予|赋予)(?:[\w\u4e00-\u9fff]{0,10}?)(权限|访问|操作|读写)"
                r"|申[请领]"
            ),
            "TRANSFER": re.compile(
                r"(转岗|调岗|调[入至]|岗位变动|部门.{0,3}(?:调整|变动|改为|变更))"
            ),
            "OFFBOARDING": re.compile(
                r"(离职|辞职|解雇|开除|离开公司|办理离职|最后工作日)"
            ),
            "JIT_REVOKE": re.compile(
                r"(临时.{0,15}权限.{0,5}(?:到期|过期|失效)|JIT.*(?:到期|回收)"
                r"|(?:临时|JIT).*权限.*(?:回收|撤销|到期|过期))"
            ),
            "INHERIT": re.compile(
                r"(继承|组织架构.{0,3}权限|上级权限.*继承)"
            ),
        }

        # 部门抽取
        dept_alt = "|".join(re.escape(d) for d in KNOWN_DEPTS)
        self.dept_pattern = re.compile(rf"({dept_alt})")

        # 角色抽取 (大写标识)
        role_alt = "|".join(re.escape(r) for r in ROLE_NAMES)
        self.role_pattern = re.compile(rf"({role_alt})")

        # 大写权限标识抽取 (不区分大小写)
        perm_alt = "|".join(re.escape(p) for p in PERMISSION_KEYWORDS if "_" in p.upper() and not p.isascii() == False)
        # 分离英文和中文权限关键词
        en_perms = [p for p in PERMISSION_KEYWORDS if p.isascii() and "_" in p]
        self.perm_upper_pattern = re.compile(
            r"(?i)\b(" + "|".join(re.escape(p) for p in en_perms) + r")\b"
        ) if en_perms else None

        # 中文权限抽取
        cn_perm_alt = "|".join(re.escape(p) for p in PERMISSION_KEYWORDS if not p.isascii())
        self.perm_cn_pattern = re.compile(rf"({cn_perm_alt})") if cn_perm_alt else None

        # 人名抽取: 中文姓氏 + 名字(1-2字) + 可选称谓
        # 名字字符集: 排除常见动词/介词/连词/功能字/部门关键词, 避免误匹配
        _name_char = (
            r"[^\s，。；;、：:（(）)从转至调入改变被将为因与和及或的了在"
            r"到对向由以而但若已再又未无有自此那哪怎"
            r"申请会要需可应能将即当该其各每某组部核心]"  # noqa
        )
        self.name_pattern = re.compile(
            r"([赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张"
            r"孔曹严华金魏陶姜戚谢邹喻柏水窦章云苏潘葛奚范彭郎"
            r"鲁韦昌马苗凤花方俞任袁柳酆鲍史唐费廉岑薛雷贺倪汤"
            r"滕殷罗毕郝邬安常乐于时傅皮下齐康伍余元卜顾孟平黄"
            r"和穆萧尹姚邵湛汪祁毛禹狄米贝明臧计伏成戴谈宋茅庞"
            r"熊纪舒屈项祝董梁杜阮蓝闵席季麻强贾路娄危江童颜郭"
            r"梅盛林刁钟徐邱骆高夏蔡田樊胡凌霍虞万支柯昝管卢莫"
            r"经房裘缪干解应宗丁宣贲邓郁单杭洪包诸左石崔吉钮龚"
            r"程嵇邢滑裴陆荣翁荀羊於惠甄麴家封芮羿储靳汲邴糜松"
            r"井段富巫乌焦巴弓牧隗山谷车侯宓蓬全郗班仰秋仲伊宫"
            r"宁仇栾暴甘钭厉戎祖武符刘景詹束龙叶幸司韶郜黎蓟薄"
            r"印宿白怀蒲邰从鄂索咸籍赖卓蔺屠蒙池乔阴鬱胥能苍双"
            r"闻莘党翟谭贡劳逄姬申扶堵冉宰郦雍卻璩桑桂濮牛寿通"
            r"边扈燕冀郏浦尚农温别庄晏柴瞿阎充慕连茹习宦艾鱼容"
            r"向古易慎戈廖庾终暨居衡步都耿满弘匡国文寇广禄阙东"
            r"欧殳沃利蔚越夔隆师巩厍聂晁勾敖融冷訾辛阚那简饶空"
            r"曾毋沙乜养鞠须丰巢关蒯相查后荆红游竺权逯盖益桓公"
            r"万俟司马上官欧阳夏侯诸葛闻人东方赫连皇甫尉迟公羊"
            r"澹台公冶宗政濮阳淳于单于太叔申屠公孙仲孙轩辕令狐"
            r"钟离宇文长孙慕容鲜于闾丘司徒司空丌官司寇仉督子车"
            r"颛孙端木巫马公西漆雕乐正壤驷公良拓跋夹谷宰父谷梁"
            r"段干百里东郭南门呼延归海羊舌微生岳帅缑亢况后有琴"
            r"梁丘左丘东门西门商牟佘佴伯赏南宫墨哈谯笪年爱阳佟]"
            rf")(?:{_name_char}){{1,2}}"
            r"(?:工|总|经理|主管|工程师|专员|哥|姐|老师|博士|主任|长)?"
        )

        # 来源/目标提取 (转岗场景)
        # 来源: "从 DEV_ROLE" / "从研发A组"
        self.transfer_source_pattern = re.compile(
            r"从\s*([A-Z_]{2,30}|[\u4e00-\u9fff]{2,8})(?:岗位|角色|部门)?"
        )
        # 目标: "转岗至 PAY_CORE_ROLE" / "改为支付核心组"
        self.transfer_target_pattern = re.compile(
            r"(?:转岗至|调至|调入|转入|改为|变更为)\s*([A-Z_]{2,30}|[\u4e00-\u9fff]{2,8})"
        )
        # 部门目标 (转岗场景): "部门从X改为Y"
        self.dept_transfer_pattern = re.compile(
            r"部门.{0,5}(?:改为|变更为|调至|调入)\s*([\u4e00-\u9fff]{2,8})"
        )

        # 原因抽取
        self.reason_pattern = re.compile(
            r"(?:因为|由于|因|为|理由[是为]|原因[是为])([\u4e00-\u9fff，。；;、\w]{2,60})"
        )

    # --------------------------------------------------------
    # 解析入口
    # --------------------------------------------------------
    def parse(self, text: str) -> Dict[str, Any]:
        """
        解析单条自然语言事件，返回结构化治理任务。
        """
        text = text.strip()
        event_type = self._detect_event_type(text)
        subject = self._extract_subject(text)
        roles = self._extract_roles(text)
        permissions = self._extract_permissions(text)
        depts = self._extract_departments(text)

        target_role = roles[0] if roles else None
        resource = permissions.copy() if permissions else []

        # 若未直接抽取到权限但提到了角色，将角色标为 resource
        if not resource and target_role:
            resource = [target_role]

        # 上下文构建
        source_dept = depts[0] if depts else None
        target_dept = depts[1] if len(depts) > 1 else None

        # 触发原因
        reason_match = self.reason_pattern.search(text)
        trigger = reason_match.group(1).strip() if reason_match else text

        # 动作类型
        action = self._determine_action(event_type, text)

        # 转岗场景: 解析 source/target 角色与部门
        pending_actions = None
        source_role = None
        if event_type == "TRANSFER":
            src_match = self.transfer_source_pattern.search(text)
            tgt_match = self.transfer_target_pattern.search(text)
            if src_match:
                source_role = src_match.group(1).strip()
            if tgt_match:
                target_role = tgt_match.group(1).strip()

            # 转岗部门: 优先用 "部门从X改为Y" 模式
            dept_tgt_match = self.dept_transfer_pattern.search(text)
            if dept_tgt_match:
                # source_dept 从 "部门从X" 中提取, 以"改为/变更为"等为边界
                dept_src = re.search(
                    r"部门.{0,3}从\s*([\u4e00-\u9fff\w]+?)\s*(?:改为|变更为|调至|调入|至)",
                    text,
                )
                if dept_src:
                    source_dept = dept_src.group(1).strip()
                target_dept = dept_tgt_match.group(1).strip()
            else:
                # 回退: 用已知部门列表的第一个和最后一个
                if depts:
                    source_dept = depts[0]
                    # 找最后一个不同于第一个的部门作为目标
                    target_dept = depts[-1] if len(depts) > 1 and depts[-1] != depts[0] else (depts[1] if len(depts) > 1 else None)

            # 转岗建议 pending_actions = GRANT(新角色) + REVOKE(旧角色)
            pending_actions = []
            if target_role:
                pending_actions.append("GRANT")
            if source_role:
                pending_actions.append("REVOKE")
            if not pending_actions:
                pending_actions = ["GRANT", "REVOKE"]

        # 优先级 (在角色/部门解析完成后计算)
        priority = self._determine_priority(event_type, resource, target_role, text)

        if event_type == "TRANSFER":
            context = {
                "source_dept": source_dept,
                "target_dept": target_dept,
                "source_role": source_role,
                "target_role": target_role,
                "requested_permissions": resource,
                "trigger": trigger,
                "priority": priority,
                "pending_actions": pending_actions,
            }
        else:
            context = {
                "source_dept": source_dept,
                "target_dept": target_dept,
                "requested_permissions": resource,
                "trigger": trigger,
                "priority": priority,
            }

        # 生成幂等 request_id
        request_id = self._generate_request_id(text, event_type)

        result = {
            "event_type": event_type,
            "subject": subject,
            "target_role": target_role,
            "action": action,
            "resource": resource,
            "context": context,
            "request_id": request_id,
        }

        # 转岗场景: 拆分为多个子任务
        if event_type == "TRANSFER" and pending_actions and len(pending_actions) > 1:
            result["events"] = self._split_transfer_tasks(
                result, source_role, target_role, source_dept, target_dept
            )

        return result

    def parse_batch(self, events: List[str]) -> List[Dict[str, Any]]:
        """批量解析事件列表"""
        return [self.parse(e) for e in events]

    def parse_file(self, filepath: str) -> List[Dict[str, Any]]:
        """从 JSON 文件批量解析"""
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)

        if isinstance(data, list):
            # 事件文本列表
            if all(isinstance(item, str) for item in data):
                return self.parse_batch(data)
            # 结构化事件列表 (含 text 字段)
            return [self.parse(item["text"]) for item in data]
        elif isinstance(data, dict):
            if "events" in data:
                items = data["events"]
                if all(isinstance(item, str) for item in items):
                    return self.parse_batch(items)
                return [self.parse(item["text"]) for item in items]
            if "text" in data:
                return [self.parse(data["text"])]

        raise ValueError(f"Unsupported input format: {type(data)}")

    # --------------------------------------------------------
    # 事件类型检测
    # --------------------------------------------------------
    def _detect_event_type(self, text: str) -> str:
        scores = {}
        for etype, pattern in self.type_patterns.items():
            matches = pattern.findall(text)
            scores[etype] = len(matches)

        # JIT_REVOKE 优先: 临时权限到期/回收在任何其他关键词之上
        if scores.get("JIT_REVOKE", 0) > 0:
            return "JIT_REVOKE"

        # OFFBOARDING 优先: 离职关键词优先于权限申请
        if scores.get("OFFBOARDING", 0) > 0:
            return "OFFBOARDING"

        # TRANSFER 优先于 PERMISSION_REQUEST
        if scores.get("TRANSFER", 0) > 0:
            return "TRANSFER"

        best = max(scores, key=scores.get)
        if scores[best] > 0:
            return best
        # 默认: 关键词回退
        if any(kw in text for kw in ["回收", "撤销", "取消", "删除", "禁用"]):
            return "JIT_REVOKE"
        if any(kw in text for kw in ["权限", "申请", "开通", "授予"]):
            return "PERMISSION_REQUEST"
        return "PERMISSION_REQUEST"

    # --------------------------------------------------------
    # 主体抽取
    # --------------------------------------------------------
    def _extract_subject(self, text: str) -> Optional[str]:
        match = self.name_pattern.search(text)
        if match:
            candidate = match.group(0)
            # 排除候选名属于已知部门的子串或前缀
            for dept in KNOWN_DEPTS:
                if candidate in dept or dept.startswith(candidate):
                    # 从匹配后的位置继续搜索
                    rest = text[match.end():]
                    alt_match = self.name_pattern.search(rest)
                    if alt_match:
                        return alt_match.group(0)
                    # 回退: 提取"XX部XX"中的XX
                    break
            else:
                return candidate
        # 回退: 提取"XX部XX"格式
        alt = re.search(r"([\u4e00-\u9fff]{2,4}部)([\u4e00-\u9fff]{1,4})", text)
        if alt:
            return alt.group(2)
        return None

    # --------------------------------------------------------
    # 部门抽取
    # --------------------------------------------------------
    def _extract_departments(self, text: str) -> List[str]:
        """按出现顺序返回部门列表"""
        matches = self.dept_pattern.findall(text)
        # 去重保序
        seen = set()
        result = []
        for m in matches:
            if m not in seen:
                seen.add(m)
                result.append(m)
        return result

    # --------------------------------------------------------
    # 角色抽取
    # --------------------------------------------------------
    def _extract_roles(self, text: str) -> List[str]:
        matches = self.role_pattern.findall(text)
        return list(dict.fromkeys(matches))

    # --------------------------------------------------------
    # 权限抽取
    # --------------------------------------------------------
    def _extract_permissions(self, text: str) -> List[str]:
        perms = []
        # 大写权限标识 (大小写不敏感)
        if self.perm_upper_pattern:
            upper_matches = self.perm_upper_pattern.findall(text)
            # 统一转为大写
            perms.extend(m.upper() for m in upper_matches)
        # 中文权限关键词
        if self.perm_cn_pattern:
            cn_matches = self.perm_cn_pattern.findall(text)
            perms.extend(cn_matches)
        # 去重
        return list(dict.fromkeys(perms))

    # --------------------------------------------------------
    # 动作判定
    # --------------------------------------------------------
    def _determine_action(self, event_type: str, text: str) -> str:
        action_map = {
            "PERMISSION_REQUEST": "GRANT",
            "OFFBOARDING": "REVOKE",
            "JIT_REVOKE": "REVOKE",
            "INHERIT": "GRANT",
            "TRANSFER": "GRANT",  # 默认 GRANT；pending_actions 中体现完整意图
        }
        action = action_map.get(event_type, "GRANT")

        # 文本中显式覆盖
        if "回收" in text or "撤销" in text or "取消" in text or "禁用" in text:
            return "REVOKE"
        if "降级" in text or "降权" in text:
            return "DEMOTE"
        if "保留" in text:
            return "RETAIN"
        if "审批" in text and event_type == "PERMISSION_REQUEST":
            return "APPROVE"

        return action

    # --------------------------------------------------------
    # 优先级判定
    # --------------------------------------------------------
    def _determine_priority(
        self,
        event_type: str,
        resources: List[str],
        target_role: Optional[str],
        text: str,
    ) -> str:
        # 离职 → 高
        if event_type == "OFFBOARDING":
            return "高"

        # 按权限敏感度判定 (大小写不敏感)
        priorities = set()
        for r in resources:
            # 同时查原值和 upper
            for k in (r, r.upper()):
                if k in PERMISSION_SENSITIVITY:
                    priorities.add(PERMISSION_SENSITIVITY[k])
        if target_role:
            for k in (target_role, target_role.upper()):
                if k in PERMISSION_SENSITIVITY:
                    priorities.add(PERMISSION_SENSITIVITY[k])

        if "高" in priorities:
            return "高"
        if "中" in priorities:
            return "中"
        if "低" in priorities:
            return "低"

        # 无资源匹配时用事件类型基线
        if event_type == "JIT_REVOKE":
            return "中"

        # 文本关键词回退
        if any(kw in text for kw in ["高敏感", "超级管理员", "生产删除", "安全委员会"]):
            return "高"
        if any(kw in text for kw in ["敏感", "薪酬", "付款", "审批", "财务"]):
            return "中"

        return "低"

    # --------------------------------------------------------
    # 转岗任务拆分
    # --------------------------------------------------------
    def _split_transfer_tasks(
        self,
        base: Dict[str, Any],
        source_role: Optional[str],
        target_role: Optional[str],
        source_dept: Optional[str],
        target_dept: Optional[str],
    ) -> List[Dict[str, Any]]:
        """将转岗事件拆分为 GRANT(新) + REVOKE(旧) 两个子任务"""
        tasks = []

        # 1) REVOKE 旧角色权限
        if source_role:
            tasks.append({
                "event_type": "TRANSFER",
                "sub_type": "REVOKE_OLD",
                "subject": base["subject"],
                "target_role": source_role,
                "action": "REVOKE",
                "resource": [source_role],
                "context": {
                    "source_dept": source_dept,
                    "target_dept": target_dept,
                    "source_role": source_role,
                    "requested_permissions": [source_role],
                    "trigger": f"转岗: 从 {source_role} 迁移至 {target_role or '新角色'}，回收旧角色权限",
                    "priority": base["context"]["priority"],
                    "transition_period_days": 7,
                },
                "request_id": f"{base['request_id']}-revoke",
            })

        # 2) GRANT 新角色权限
        if target_role:
            tasks.append({
                "event_type": "TRANSFER",
                "sub_type": "GRANT_NEW",
                "subject": base["subject"],
                "target_role": target_role,
                "action": "GRANT",
                "resource": [target_role],
                "context": {
                    "source_dept": source_dept,
                    "target_dept": target_dept,
                    "target_role": target_role,
                    "requested_permissions": [target_role],
                    "trigger": f"转岗: 从 {source_role or '旧角色'} 迁移至 {target_role}，开通新角色权限",
                    "priority": base["context"]["priority"],
                },
                "request_id": f"{base['request_id']}-grant",
            })

        return tasks

    # --------------------------------------------------------
    # 幂等 request_id 生成
    # --------------------------------------------------------
    def _generate_request_id(self, text: str, event_type: str) -> str:
        ts = datetime.utcnow().strftime("%Y%m%d%H%M%S")
        short_uuid = uuid.uuid4().hex[:8]
        return f"req-{event_type}-{ts}-{short_uuid}"


# ============================================================
# CLI 入口
# ============================================================
def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="PermiNexus 事件感知与意图解析引擎",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python event_parser.py "财务部刘工申请 APPROVE_PAYMENT 权限，因为他要处理供应商付款审批"
  python event_parser.py --file sample_events.json
  python event_parser.py --file sample_events.json --pretty
  python event_parser.py --file sample_events.json --output result.json
        """,
    )
    parser.add_argument(
        "event_text",
        nargs="?",
        help="自然语言事件文本",
    )
    parser.add_argument(
        "--file", "-f",
        help="从 JSON 文件批量解析事件",
    )
    parser.add_argument(
        "--output", "-o",
        help="输出 JSON 文件路径（默认 stdout）",
    )
    parser.add_argument(
        "--pretty", "-p",
        action="store_true",
        default=True,
        help="格式化 JSON 输出 (默认启用)",
    )
    parser.add_argument(
        "--compact", "-c",
        action="store_true",
        help="紧凑 JSON 输出",
    )

    args = parser.parse_args()

    if not args.event_text and not args.file:
        parser.print_help()
        sys.exit(1)

    ep = EventParser()

    try:
        if args.file:
            results = ep.parse_file(args.file)
        else:
            results = [ep.parse(args.event_text)]

        indent = 2 if args.pretty and not args.compact else None
        output = json.dumps(
            results if len(results) > 1 else results[0],
            ensure_ascii=False,
            indent=indent,
        )

        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(output)
                f.write("\n")
            print(f"✅ 解析完成，输出: {args.output}", file=sys.stderr)
        else:
            print(output)

    except Exception as e:
        print(f"❌ 解析失败: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
