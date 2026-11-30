import logging

from pydantic_ai.exceptions import (
    AgentRunError,
    ModelAPIError,
    ModelHTTPError,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
    UserError,
)

log = logging.getLogger('obeg.runs')


def failure_message(error: Exception, unchanged: str) -> str:
    """What the user reads when a run fails; `unchanged` is what the failed Turn left as it was."""
    left = f'{unchanged} was not changed.'
    match error:
        case UsageLimitExceeded():
            return f'The agent used up its limit for one Turn; {left}'
        case UnexpectedModelBehavior():
            return f'The model kept failing the checks; {left}'
        case UserError():
            return 'The model is not set up (check OPENROUTER_API_KEY); see the server log.'
        case ModelHTTPError(status_code=401 | 402 | 403 as code):
            return f'The model service refused the request ({code}): check the API key and credit.'
        case ModelAPIError():
            return f'The model service failed ({type(error).__name__}); try again later.'
        case AgentRunError():
            return f'The agent stopped unexpectedly; {left}'
        case _:
            log.exception('run failed', exc_info=error)
            return f'Something went wrong; {left} See the server log.'
