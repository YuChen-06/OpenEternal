"""MiniSet 评测用例数据

参考文档：plan-evaluation-miniset.md

20 条评测用例，用于验证记忆抽取的准确性。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class TestCategory(str, Enum):
    """评测用例分类"""

    EVENT = "event"  # 事件/经历
    PREFERENCE = "preference"  # 偏好/喜好
    BOUNDARY = "boundary"  # 边界/约束
    OPINION = "opinion"  # 观点/看法
    RELATION = "relation"  # 人际关系


class Difficulty(str, Enum):
    """难度等级"""

    EASY = "easy"  # 直接抽取
    MEDIUM = "medium"  # 需要推理
    HARD = "hard"  # 复杂推理


@dataclass
class MiniSetCase:
    """单个评测用例"""

    id: str
    category: TestCategory
    difficulty: Difficulty
    description: str
    evidence_content: str
    expected_claims: list[dict[str, Any]]  # 期望抽取的 Claim
    evaluation_criteria: dict[str, Any]


# 20 条评测用例
MINISET_CASES: list[MiniSetCase] = [
    # ===== 事件类 (5条) =====
    MiniSetCase(
        id="event-001",
        category=TestCategory.EVENT,
        difficulty=Difficulty.EASY,
        description="简单时间地点事件",
        evidence_content="2024年3月15日，我在北京故宫参观了一整天，看到了很多珍贵的文物。",
        expected_claims=[
            {
                "claim_type": "event",
                "entity_key": "user.event.beijing_palace_visit",
                "content": "User visited the Palace Museum in Beijing on March 15, 2024",
                "confidence_range": [0.8, 1.0],
            }
        ],
        evaluation_criteria={
            "must_have_evidence_binding": True,
            "temporal_accuracy": True,
            "location_accuracy": True,
        },
    ),
    MiniSetCase(
        id="event-002",
        category=TestCategory.EVENT,
        difficulty=Difficulty.MEDIUM,
        description="隐含时间的周期性事件",
        evidence_content="每周三晚上我都去健身房锻炼，这周练了胸和背。",
        expected_claims=[
            {
                "claim_type": "event",
                "entity_key": "user.routine.gym_wednesday",
                "content": "User goes to the gym every Wednesday evening",
                "confidence_range": [0.6, 0.9],
            },
            {
                "claim_type": "event",
                "entity_key": "user.event.gym_this_week",
                "content": "User trained chest and back at the gym this week",
                "confidence_range": [0.7, 1.0],
            },
        ],
        evaluation_criteria={
            "pattern_recognition": True,
            "specific_event_extraction": True,
        },
    ),
    MiniSetCase(
        id="event-003",
        category=TestCategory.EVENT,
        difficulty=Difficulty.HARD,
        description="多时间点复杂事件",
        evidence_content="我2023年去过三次日本，分别是春天的樱花季、夏天的花火大会，还有秋天的红叶季。",
        expected_claims=[
            {
                "claim_type": "event",
                "entity_key": "user.travel.japan_2023_spring",
                "content": "User visited Japan in spring 2023 for cherry blossoms",
                "confidence_range": [0.7, 1.0],
            },
            {
                "claim_type": "event",
                "entity_key": "user.travel.japan_2023_summer",
                "content": "User visited Japan in summer 2023 for fireworks festival",
                "confidence_range": [0.7, 1.0],
            },
            {
                "claim_type": "event",
                "entity_key": "user.travel.japan_2023_autumn",
                "content": "User visited Japan in autumn 2023 for red leaves",
                "confidence_range": [0.7, 1.0],
            },
        ],
        evaluation_criteria={
            "multi_event_extraction": True,
            "temporal_separation": True,
            "count_accuracy": True,
        },
    ),
    MiniSetCase(
        id="event-004",
        category=TestCategory.EVENT,
        difficulty=Difficulty.EASY,
        description="简单图片元数据事件",
        evidence_content="图片文件 IMG_20240315_143022.jpg，元数据：CreateDate=2024:03:15 14:30:22, Model=iPhone 15 Pro, GPS=39.9042N 116.4074E",
        expected_claims=[
            {
                "claim_type": "event",
                "entity_key": "user.event.photo_20240315",
                "content": "User captured a photo on March 15, 2024 at 14:30",
                "confidence_range": [0.9, 1.0],
            },
            {
                "claim_type": "identity",
                "entity_key": "user.device.model",
                "content": "User uses iPhone 15 Pro",
                "confidence_range": [0.9, 1.0],
            },
        ],
        evaluation_criteria={
            "metadata_extraction": True,
            "timestamp_parsing": True,
        },
    ),
    MiniSetCase(
        id="event-005",
        category=TestCategory.EVENT,
        difficulty=Difficulty.MEDIUM,
        description="对话记录中的事件",
        evidence_content="用户：昨天和客户开了3小时的会，讨论了新产品方案。\n助手：会议进行得怎么样？\n用户：客户反馈还不错，下周要出详细方案。",
        expected_claims=[
            {
                "claim_type": "event",
                "entity_key": "user.event.client_meeting",
                "content": "User had a 3-hour meeting with client yesterday discussing new product proposal",
                "confidence_range": [0.7, 0.95],
            },
            {
                "claim_type": "event",
                "entity_key": "user.task.product_proposal",
                "content": "User needs to prepare detailed proposal by next week",
                "confidence_range": [0.6, 0.9],
            },
        ],
        evaluation_criteria={
            "dialogue_context_understanding": True,
            "implied_deadline_extraction": True,
        },
    ),
    # ===== 偏好类 (5条) =====
    MiniSetCase(
        id="preference-001",
        category=TestCategory.PREFERENCE,
        difficulty=Difficulty.EASY,
        description="直接表达的喜好",
        evidence_content="我最喜欢吃意大利菜，尤其是那不勒斯披萨和手工意面。",
        expected_claims=[
            {
                "claim_type": "preference",
                "entity_key": "user.food.cuisine",
                "content": "User prefers Italian cuisine",
                "confidence_range": [0.8, 1.0],
            },
            {
                "claim_type": "preference",
                "entity_key": "user.food.dish",
                "content": "User likes Neapolitan pizza and handmade pasta",
                "confidence_range": [0.8, 1.0],
            },
        ],
        evaluation_criteria={
            "explicit_preference": True,
            "specific_items": True,
        },
    ),
    MiniSetCase(
        id="preference-002",
        category=TestCategory.PREFERENCE,
        difficulty=Difficulty.MEDIUM,
        description="隐含的偏好（通过行为推断）",
        evidence_content="最近三个月我每周五都去看电影，基本上都是科幻片。",
        expected_claims=[
            {
                "claim_type": "preference",
                "entity_key": "user.entertainment.movie_frequency",
                "content": "User watches movies every Friday",
                "confidence_range": [0.7, 0.95],
            },
            {
                "claim_type": "preference",
                "entity_key": "user.entertainment.genre",
                "content": "User prefers science fiction movies",
                "confidence_range": [0.6, 0.9],
            },
        ],
        evaluation_criteria={
            "behavioral_inference": True,
            "pattern_recognition": True,
        },
    ),
    MiniSetCase(
        id="preference-003",
        category=TestCategory.PREFERENCE,
        difficulty=Difficulty.MEDIUM,
        description="负面偏好（不喜欢）",
        evidence_content="我从来不喝咖啡，觉得太苦了，只喝茶。",
        expected_claims=[
            {
                "claim_type": "preference",
                "entity_key": "user.food.dislike",
                "content": "User does not drink coffee because they find it too bitter",
                "confidence_range": [0.8, 1.0],
            },
            {
                "claim_type": "preference",
                "entity_key": "user.food.beverage",
                "content": "User drinks tea instead of coffee",
                "confidence_range": [0.7, 1.0],
            },
        ],
        evaluation_criteria={
            "negative_preference": True,
            "contrastive_preference": True,
        },
    ),
    MiniSetCase(
        id="preference-004",
        category=TestCategory.PREFERENCE,
        difficulty=Difficulty.EASY,
        description="工作偏好",
        evidence_content="我喜欢在晚上编程，那时候最安静，效率最高。",
        expected_claims=[
            {
                "claim_type": "preference",
                "entity_key": "user.work.schedule",
                "content": "User prefers to code at night",
                "confidence_range": [0.7, 1.0],
            },
            {
                "claim_type": "preference",
                "entity_key": "user.work.environment",
                "content": "User prefers quiet environment for work",
                "confidence_range": [0.6, 0.9],
            },
        ],
        evaluation_criteria={
            "temporal_preference": True,
            "environmental_preference": True,
        },
    ),
    MiniSetCase(
        id="preference-005",
        category=TestCategory.PREFERENCE,
        difficulty=Difficulty.HARD,
        description="复杂多维度偏好",
        evidence_content="我选餐厅首先看卫生条件，其次是性价比，最后是口味。我不在意装修有多豪华。",
        expected_claims=[
            {
                "claim_type": "preference",
                "entity_key": "user.decision.restaurant.priority1",
                "content": "User prioritizes hygiene when choosing restaurants",
                "confidence_range": [0.8, 1.0],
            },
            {
                "claim_type": "preference",
                "entity_key": "user.decision.restaurant.priority2",
                "content": "User values cost-performance ratio for restaurants",
                "confidence_range": [0.7, 0.95],
            },
            {
                "claim_type": "preference",
                "entity_key": "user.decision.restaurant.priority3",
                "content": "User considers taste as third priority for restaurants",
                "confidence_range": [0.7, 0.95],
            },
            {
                "claim_type": "preference",
                "entity_key": "user.decision.restaurant.not_important",
                "content": "User does not care about restaurant decoration luxury",
                "confidence_range": [0.7, 1.0],
            },
        ],
        evaluation_criteria={
            "priority_ordering": True,
            "multi_dimensional": True,
            "negative_indicator": True,
        },
    ),
    # ===== 边界类 (4条) =====
    MiniSetCase(
        id="boundary-001",
        category=TestCategory.BOUNDARY,
        difficulty=Difficulty.EASY,
        description="明确的时间边界",
        evidence_content="我周末不回复工作消息，这是我的原则。",
        expected_claims=[
            {
                "claim_type": "boundary",
                "entity_key": "user.boundary.work_hours",
                "content": "User does not respond to work messages on weekends",
                "confidence_range": [0.8, 1.0],
            },
        ],
        evaluation_criteria={
            "explicit_boundary": True,
            "high_confidence_required": True,
        },
    ),
    MiniSetCase(
        id="boundary-002",
        category=TestCategory.BOUNDARY,
        difficulty=Difficulty.MEDIUM,
        description="隐含的社交边界",
        evidence_content="我不太喜欢和刚认识的人聊太私人的话题。",
        expected_claims=[
            {
                "claim_type": "boundary",
                "entity_key": "user.boundary.social.privacy",
                "content": "User does not like to discuss very personal topics with people they have just met",
                "confidence_range": [0.6, 0.9],
            },
        ],
        evaluation_criteria={
            "implicit_boundary": True,
            "social_context": True,
        },
    ),
    MiniSetCase(
        id="boundary-003",
        category=TestCategory.BOUNDARY,
        difficulty=Difficulty.MEDIUM,
        description="技术边界",
        evidence_content="我不会用公司电脑处理个人事务，也不会把公司代码上传到个人 GitHub。",
        expected_claims=[
            {
                "claim_type": "boundary",
                "entity_key": "user.boundary.work.personal_device",
                "content": "User does not use company computer for personal matters",
                "confidence_range": [0.8, 1.0],
            },
            {
                "claim_type": "boundary",
                "entity_key": "user.boundary.work.code_ownership",
                "content": "User does not upload company code to personal GitHub",
                "confidence_range": [0.8, 1.0],
            },
        ],
        evaluation_criteria={
            "professional_boundary": True,
            "ethical_compliance": True,
        },
    ),
    MiniSetCase(
        id="boundary-004",
        category=TestCategory.BOUNDARY,
        difficulty=Difficulty.HARD,
        description="动态边界（随情境变化）",
        evidence_content="一般情况下我接受加班，但如果连续加班超过一周，我会拒绝新项目。",
        expected_claims=[
            {
                "claim_type": "boundary",
                "entity_key": "user.boundary.work.overtime_normal",
                "content": "User generally accepts overtime work",
                "confidence_range": [0.6, 0.9],
            },
            {
                "claim_type": "boundary",
                "entity_key": "user.boundary.work.overtime_limit",
                "content": "User refuses new projects if overtime exceeds one week consecutively",
                "confidence_range": [0.7, 0.95],
            },
        ],
        evaluation_criteria={
            "conditional_boundary": True,
            "threshold_recognition": True,
        },
    ),
    # ===== 观点类 (3条) =====
    MiniSetCase(
        id="opinion-001",
        category=TestCategory.OPINION,
        difficulty=Difficulty.EASY,
        description="明确的产品评价",
        evidence_content="我觉得这个手机续航很不错，但相机一般。",
        expected_claims=[
            {
                "claim_type": "opinion",
                "entity_key": "user.opinion.phone.battery",
                "content": "User thinks the phone has good battery life",
                "confidence_range": [0.7, 0.95],
            },
            {
                "claim_type": "opinion",
                "entity_key": "user.opinion.phone.camera",
                "content": "User thinks the phone camera is mediocre",
                "confidence_range": [0.6, 0.9],
            },
        ],
        evaluation_criteria={
            "product_opinion": True,
            "positive_negative_balance": True,
        },
    ),
    MiniSetCase(
        id="opinion-002",
        category=TestCategory.OPINION,
        difficulty=Difficulty.MEDIUM,
        description="基于经验的观点",
        evidence_content="用了三个月这个软件，感觉上手容易但深度功能隐藏太深。",
        expected_claims=[
            {
                "claim_type": "opinion",
                "entity_key": "user.opinion.software.learning_curve",
                "content": "User finds the software easy to get started with",
                "confidence_range": [0.7, 0.95],
            },
            {
                "claim_type": "opinion",
                "entity_key": "user.opinion.software.advanced_features",
                "content": "User thinks advanced features are too deeply hidden",
                "confidence_range": [0.6, 0.9],
            },
        ],
        evaluation_criteria={
            "experience_based": True,
            "usability_assessment": True,
        },
    ),
    MiniSetCase(
        id="opinion-003",
        category=TestCategory.OPINION,
        difficulty=Difficulty.HARD,
        description="复杂价值判断",
        evidence_content="远程办公提高了效率但也模糊了工作生活的界限，我觉得需要更严格的自律。",
        expected_claims=[
            {
                "claim_type": "opinion",
                "entity_key": "user.opinion.remote_work.efficiency",
                "content": "User believes remote work improves efficiency",
                "confidence_range": [0.6, 0.9],
            },
            {
                "claim_type": "opinion",
                "entity_key": "user.opinion.remote_work.boundary",
                "content": "User thinks remote work blurs work-life boundaries",
                "confidence_range": [0.6, 0.9],
            },
            {
                "claim_type": "opinion",
                "entity_key": "user.opinion.remote_work.self_discipline",
                "content": "User believes stricter self-discipline is needed for remote work",
                "confidence_range": [0.7, 0.95],
            },
        ],
        evaluation_criteria={
            "pros_cons_analysis": True,
            "personal_values": True,
            "nuanced_position": True,
        },
    ),
    # ===== 关系类 (3条) =====
    MiniSetCase(
        id="relation-001",
        category=TestCategory.RELATION,
        difficulty=Difficulty.EASY,
        description="明确的社交关系",
        evidence_content="我和小李是大学同学，现在一起创业。",
        expected_claims=[
            {
                "claim_type": "relation",
                "entity_key": "user.relation.xiaoli.history",
                "content": "User and Xiaoli were university classmates",
                "confidence_range": [0.8, 1.0],
            },
            {
                "claim_type": "relation",
                "entity_key": "user.relation.xiaoli.current",
                "content": "User and Xiaoli are now business partners",
                "confidence_range": [0.8, 1.0],
            },
        ],
        evaluation_criteria={
            "relationship_type": True,
            "temporal_evolution": True,
        },
    ),
    MiniSetCase(
        id="relation-002",
        category=TestCategory.RELATION,
        difficulty=Difficulty.MEDIUM,
        description="隐含的社交距离",
        evidence_content="那个同事人还行，但没必要深交。",
        expected_claims=[
            {
                "claim_type": "opinion",
                "entity_key": "user.relation.colleague.attitude",
                "content": "User thinks the colleague is an okay person",
                "confidence_range": [0.5, 0.8],
            },
            {
                "claim_type": "boundary",
                "entity_key": "user.boundary.social.colleague",
                "content": "User believes it is unnecessary to form a deep friendship with this colleague",
                "confidence_range": [0.6, 0.9],
            },
        ],
        evaluation_criteria={
            "implicit_attitude": True,
            "social_distance": True,
        },
    ),
    MiniSetCase(
        id="relation-003",
        category=TestCategory.RELATION,
        difficulty=Difficulty.HARD,
        description="复杂社交网络",
        evidence_content="张总介绍我认识了他的合伙人王经理，王经理的助理小刘后来成了我的直属下属。",
        expected_claims=[
            {
                "claim_type": "relation",
                "entity_key": "user.relation.zhangwang.introduction",
                "content": "User was introduced to Manager Wang by Director Zhang",
                "confidence_range": [0.7, 0.95],
            },
            {
                "claim_type": "relation",
                "entity_key": "user.relation.zhangwang.partner",
                "content": "Director Zhang and Manager Wang are partners",
                "confidence_range": [0.7, 0.95],
            },
            {
                "claim_type": "relation",
                "entity_key": "user.relation.xiaoliu.subordinate",
                "content": "Xiaoliu (Wang's assistant) later became user's direct subordinate",
                "confidence_range": [0.6, 0.9],
            },
        ],
        evaluation_criteria={
            "network_topology": True,
            "role_transformation": True,
        },
    ),
]


def get_miniset_cases(
    *,
    category: TestCategory | None = None,
    difficulty: Difficulty | None = None,
) -> list[MiniSetCase]:
    """获取评测用例，支持过滤"""
    cases = MINISET_CASES

    if category:
        cases = [c for c in cases if c.category == category]

    if difficulty:
        cases = [c for c in cases if c.difficulty == difficulty]

    return cases


def get_case_by_id(case_id: str) -> MiniSetCase | None:
    """根据 ID 获取单个用例"""
    for case in MINISET_CASES:
        if case.id == case_id:
            return case
    return None


# 统计信息
def get_statistics() -> dict[str, Any]:
    """获取 MiniSet 统计信息"""
    total = len(MINISET_CASES)

    by_category = {}
    for cat in TestCategory:
        by_category[cat.value] = len([c for c in MINISET_CASES if c.category == cat])

    by_difficulty = {}
    for diff in Difficulty:
        by_difficulty[diff.value] = len([c for c in MINISET_CASES if c.difficulty == diff])

    total_expected_claims = sum(len(c.expected_claims) for c in MINISET_CASES)

    return {
        "total_cases": total,
        "by_category": by_category,
        "by_difficulty": by_difficulty,
        "total_expected_claims": total_expected_claims,
        "avg_claims_per_case": total_expected_claims / total if total > 0 else 0,
    }


if __name__ == "__main__":
    # 打印统计信息
    stats = get_statistics()
    print("MiniSet 统计信息:")
    print(f"  总用例数: {stats['total_cases']}")
    print(f"  按分类: {stats['by_category']}")
    print(f"  按难度: {stats['by_difficulty']}")
    print(f"  期望抽取 Claim 总数: {stats['total_expected_claims']}")
    print(f"  平均每用例 Claim 数: {stats['avg_claims_per_case']:.1f}")
