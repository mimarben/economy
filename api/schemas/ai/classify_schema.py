from pydantic import BaseModel, Field


class ClassifyRequest(BaseModel):
    transactions: list[dict] = Field(default_factory=list, max_length=500)
    rules: list[dict] = Field(default_factory=list, max_length=100)