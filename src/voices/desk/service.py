from dataclasses import asdict

from .contracts import identify, window_request
from .inputs import review_input
from ..captions.contracts import key
from ..clock.service import verify_pair
from ..consent.service import compare_sheets
from ..findings.service import prepare
from ..vault.service import Vault


class Workbench:
    def __init__(self, state):
        self.vault = Vault(state)

    def permissions(self, body):
        machine, listener, declared, sheet, use = review_input(body)
        verify_pair(machine.ref, listener.ref)
        return compare_sheets((machine, listener), declared, sheet, use)

    def prepare(self, body):
        case = identify(body)
        machine, listener, _, sheet, use = review_input(body)
        case_draft = prepare(case, machine, listener, sheet, use, body.get('tolerance_us', 80_000))
        self.vault.deposit(case_draft)
        return self.vault.index(case)

    def index(self, body):
        return self.vault.index(identify(body))

    def window(self, body):
        return self.vault.witness(*window_request(body))

    def withdraw(self, body):
        case = identify(body)
        speaker = key(body.get('speaker'), 'speaker')
        erased = self.vault.erase(case, speaker)
        return asdict(erased)
