from pathlib import Path

import yaml
from pydantic import BaseModel


class Prompts(BaseModel):
    learning_instructions: str
    studio_instructions: str
    design_system_changed: str
    stopped_turn: str


PROMPTS = Prompts.model_validate(
    yaml.safe_load((Path(__file__).parent / 'prompts.yaml').read_text(encoding='utf-8'))
)
