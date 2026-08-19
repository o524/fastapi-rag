# 延迟导入，避免在 import 时执行有副作用的初始化代码
# 使用时通过 from enterprise_ai_middleware.module6_deployment.gateway import app 显式导入

__all__ = ["gateway_app", "create_token", "verify_token", "EnterpriseChecklist"]


def get_gateway_app():
    from enterprise_ai_middleware.module6_deployment.gateway import app
    return app


def get_auth():
    from enterprise_ai_middleware.module6_deployment.auth import create_token, verify_token
    return create_token, verify_token


def get_checklist():
    from enterprise_ai_middleware.module6_deployment.checklist import EnterpriseChecklist
    return EnterpriseChecklist