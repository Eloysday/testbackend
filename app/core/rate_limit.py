from slowapi import Limiter
from slowapi.util import get_ipaddr


# 全局宽松兜底：
# 主要用于防止前端/采集端异常循环请求把服务打满，
# 不替代登录等高风险接口的更细粒度限流。
# 这里刻意放宽，避免同一公司出口 IP 下多人正常办公被误伤。
limiter = Limiter(key_func=get_ipaddr, default_limits=["5000/minute"])
