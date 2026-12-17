# -*- coding: utf-8 -*-
"""业务异常。与数据库错误、编程错误区分开，统一交给错误处理器转成用户提示。"""


class BizError(Exception):
    """可预期的业务错误：库存不足、重复下单、越权……"""

    def __init__(self, message, code="BIZ_ERROR", http=400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http = http

    def __str__(self):
        return self.message


class AuthError(BizError):
    def __init__(self, message="请先登录"):
        super().__init__(message, code="UNAUTHORIZED", http=401)


class ForbiddenError(BizError):
    def __init__(self, message="无权访问该资源"):
        super().__init__(message, code="FORBIDDEN", http=403)


class NotFoundError(BizError):
    def __init__(self, message="记录不存在"):
        super().__init__(message, code="NOT_FOUND", http=404)