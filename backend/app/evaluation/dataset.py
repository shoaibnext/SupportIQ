from pydantic import BaseModel


class EvalCase(BaseModel):
    """One ground-truth question/answer pair for evaluation.

    `gold_source` is a text fragment expected to appear in a retrieved chunk
    that supports the answer. Retrieval is scored by whether the top-k chunks
    contain this fragment.
    """

    question: str
    gold_answer: str
    gold_source: str


# Default dataset. Each gold_source fragment should be embeddable text that a
# real ingestion run of the matching policy would produce.
DEFAULT_EVAL_CASES: list[EvalCase] = [
    EvalCase(
        question="Can I get a refund after 30 days?",
        gold_answer="No, refunds are only available within 30 days of purchase.",
        gold_source="refund within 30 days of purchase",
    ),
    EvalCase(
        question="How long does standard shipping take?",
        gold_answer="Standard shipping takes 3 to 5 business days.",
        gold_source="Standard shipping takes 3 to 5 business days",
    ),
    EvalCase(
        question="What should I do with my warranty card?",
        gold_answer="Keep the warranty card with your receipt to file a claim.",
        gold_source="Keep the warranty card",
    ),
]
