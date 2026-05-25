class BusinessException(Exception):
    """业务异常，由全局异常处理器转换成统一响应。"""

    def __init__(self, message: str, code: int = -1, status_code: int = 400):
        self.message = message
        self.code = code
        self.status_code = status_code
        super().__init__(message)
