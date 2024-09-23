import time
from typing import Optional
from dataclasses import dataclass

@dataclass
class TranslationMetric:
    latency_ms: float
    source_tokens: int
    target_tokens: int
    model_version: str

class AnalyticsPipeline:
    def __init__(self):
        self.metrics_store = []

    def log_translation(self, metric: TranslationMetric):
        self.metrics_store.append(metric)
        if len(self.metrics_store) > 1000:
            self._flush_to_data_warehouse()

    def _flush_to_data_warehouse(self):
        # Simulate flushing batch data to Snowflake/BigQuery
        time.sleep(0.5)
        self.metrics_store = []
        return True
