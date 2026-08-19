# 延迟导入，避免循环依赖

__all__ = ["DatasetBuilder", "train_lora"]


def get_dataset_builder():
    from enterprise_ai_middleware.module4_finetune.dataset_builder import DatasetBuilder
    return DatasetBuilder


def get_train():
    from enterprise_ai_middleware.module4_finetune.train import train_lora
    return train_lora