import secrets
import time
import uuid


def uuid7_str() -> str:
    unix_ms = int(time.time() * 1000)
    unix_ms &= (1 << 48) - 1

    rand_a = secrets.randbits(12)
    rand_b = secrets.randbits(62)

    value = 0
    value |= unix_ms << 80
    value |= 0x7 << 76
    value |= (rand_a & 0xFFF) << 64
    value |= 0x2 << 62
    value |= rand_b & ((1 << 62) - 1)

    return str(uuid.UUID(int=value))


def generate_relation_id() -> str:
    """生成关系 ID（使用 UUID v7）"""
    return uuid7_str()
