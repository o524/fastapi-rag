# 延迟导入，避免循环依赖

__all__ = ["RAGEvaluator", "EvaluationReport"]


def get_evaluator():
    from enterprise_ai_middleware.module3_evaluation.evaluator import RAGEvaluator
    return RAGEvaluator


def get_report():
    from enterprise_ai_middleware.module3_evaluation.report import EvaluationReport
    return EvaluationReport