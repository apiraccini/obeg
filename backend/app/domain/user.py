from datetime import datetime

from pydantic import BaseModel

DEMO_USER_ID = 'demo'


class User(BaseModel):
    id: str
    name: str
    created_at: datetime
