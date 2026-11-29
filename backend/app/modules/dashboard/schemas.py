from datetime import datetime
from pydantic import BaseModel

class Summary(BaseModel):
    as_of: datetime
    currency: str
    counts: dict[str, int]
    transactions_available: bool = False
    transaction_message: str = 'No transaction services are connected yet.'
