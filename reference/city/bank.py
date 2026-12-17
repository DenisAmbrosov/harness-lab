"""The banks: loan payments, defaults, new loans, and from CR2 the money between the two banks
(R31-R34, R44, R45)."""

from .constants import (
    BANK_FLOOR,
    INTEREST_PCT,
    INTEREST_PCT_BY_BANK,
    LOAN_DEFAULT_MISSES,
    LOAN_MIN,
    LOAN_MULTIPLE,
    LOAN_MULTIPLE_WATCH,
    LOAN_PERIOD,
    LOAN_TERM,
    LOAN_TERM_BY_BANK,
)
from .ledger import BANK, bank_account, business_account
from .model import DEFAULTED, GOOD, WATCH, Business, Loan, World, active_businesses, workers_of
from .pay import full_wage
from .stages import TWO_BANKS

BANK_IDS = (1, 2)


def account_of(world: World, bank_id: int) -> str:
    """G5: one account `bank` before CR2, `bank1` and `bank2` after."""
    return bank_account(bank_id) if world.stage >= TWO_BANKS else BANK


def interest_pct(world: World, loan: Loan) -> int:
    return INTEREST_PCT_BY_BANK[loan.bank] if world.stage >= TWO_BANKS else INTEREST_PCT


def loan_term(world: World, bank_id: int) -> int:
    return LOAN_TERM_BY_BANK[bank_id] if world.stage >= TWO_BANKS else LOAN_TERM


def collect_loan_payments(world: World) -> None:
    """R32 and R33, step 5: every loan due today is paid in full or missed."""
    for business in active_businesses(world):
        loan = business.loan
        if loan is None or loan.next_due != world.day:
            continue
        interest = loan.outstanding * interest_pct(world, loan) // 100  # R32.1
        part = min(loan.installment, loan.outstanding)
        due = part + interest
        if world.ledger.cash(business_account(business.id)) >= due:
            pay_installment(world, business, loan, part, interest)
        else:
            miss_payment(world, business, loan, due)


def pay_installment(world: World, business: Business, loan: Loan, part: int, interest: int) -> None:
    """R32.2: principal first, then interest. A loan paid down to 0 is removed."""
    account = business_account(business.id)
    lender = account_of(world, loan.bank)
    world.ledger.transfer(world.day, account, lender, part, "loan_principal")
    world.ledger.transfer(world.day, account, lender, interest, "loan_interest")
    loan.outstanding -= part
    if loan.outstanding == 0:
        business.loan = None
        world.events.add(world.day, "loan_repaid", building=business.id)
    else:
        loan.next_due += LOAN_PERIOD


def miss_payment(world: World, business: Business, loan: Loan, due: int) -> None:
    """R33: nothing is paid; LOAN_DEFAULT_MISSES misses on one loan make it default."""
    loan.missed += 1
    world.events.add(world.day, "loan_payment_missed", building=business.id, amount=due)
    if loan.missed < LOAN_DEFAULT_MISSES:
        loan.next_due += LOAN_PERIOD
    else:
        default_loan(world, business)


def default_loan(world: World, business: Business) -> None:
    """R33.1-3 (also used by R36.2): seize what cash covers, write off the rest, close the loan."""
    loan = business.loan
    assert loan is not None
    account = business_account(business.id)
    seized = min(world.ledger.cash(account), loan.outstanding)
    world.ledger.transfer(world.day, account, account_of(world, loan.bank), seized, "loan_seizure")
    written_off = loan.outstanding - seized
    world.events.add(world.day, "loan_default", building=business.id, amount=written_off)
    business.loan = None
    if world.stage >= TWO_BANKS and business.credit == GOOD:
        # R33.3 (CR2): the first default puts the business on watch at the other bank.
        business.credit = WATCH
        business.bank = other_bank(loan.bank)
        world.events.add(world.day, "moved_bank", building=business.id, amount=business.bank)
    else:
        business.credit = DEFAULTED


def other_bank(bank_id: int) -> int:
    return 3 - bank_id


def wage_bill(world: World, business: Business) -> int:
    """R31.3: the full wages of all its workers, present or not (no late cut)."""
    return sum(full_wage(world, worker) for worker in workers_of(world, business))


def issue_loans(world: World) -> None:
    """R31, step 6: a business short of a day's wages borrows a multiple of its recent revenue."""
    for business in active_businesses(world):
        if business.loan is not None or business.credit == DEFAULTED:  # R31.1, R31.2
            continue
        account = business_account(business.id)
        if world.ledger.cash(account) >= wage_bill(world, business):  # R31.3
            continue
        if world.stage >= TWO_BANKS:
            amount = fund_loan(world, business)
        else:
            amount = min(LOAN_MULTIPLE * sum(business.revenue), world.ledger.cash(BANK))  # R31.4
        if amount < LOAN_MIN:
            continue
        lender = business.bank if world.stage >= TWO_BANKS else 1
        world.ledger.transfer(world.day, account_of(world, lender), account, amount, "loan")
        term = loan_term(world, lender)
        business.loan = Loan(
            principal=amount,
            outstanding=amount,
            installment=(amount + term - 1) // term,
            next_due=world.day + LOAN_PERIOD,
            missed=0,
            bank=lender,
        )
        world.events.add(world.day, "loan_issued", building=business.id, amount=amount)


def fund_loan(world: World, business: Business) -> int:
    """R31.4-7 (CR2): the amount the business's bank lends, after help from the other bank.

    The other bank's money moves only when a loan of at least LOAN_MIN follows.
    """
    multiple = LOAN_MULTIPLE if business.credit == GOOD else LOAN_MULTIPLE_WATCH
    want = multiple * sum(business.revenue)
    lender, other = business.bank, other_bank(business.bank)
    lender_cash = world.ledger.cash(bank_account(lender))
    support = 0
    if lender_cash < want:
        spare = max(0, world.ledger.cash(bank_account(other)) - BANK_FLOOR)
        support = min(want - lender_cash, spare)
    amount = min(want, lender_cash + support)
    if amount >= LOAN_MIN:
        move_between_banks(world, other, lender, support)
    return amount


def move_between_banks(world: World, source: int, target: int, amount: int) -> None:
    """R44: every transfer between the banks moves the one position between them."""
    world.ledger.transfer(
        world.day, bank_account(source), bank_account(target), amount, "interbank"
    )
    world.interbank += amount if source == 1 else -amount


def settle_between_banks(world: World) -> None:
    """R45, step 5a: the bank that owes the other pays back what it holds above BANK_FLOOR."""
    if world.interbank == 0:
        return
    debtor = 2 if world.interbank > 0 else 1
    spare = max(0, world.ledger.cash(bank_account(debtor)) - BANK_FLOOR)
    move_between_banks(world, debtor, other_bank(debtor), min(abs(world.interbank), spare))


def due_from_other(world: World, bank_id: int) -> int:
    """R44: what the other bank owes this one, never below 0."""
    return max(0, world.interbank if bank_id == 1 else -world.interbank)


def receivable(world: World, bank_id: int | None = None) -> int:
    """R34: the sum of outstanding over the loan records (of one bank from CR2)."""
    return sum(
        b.loan.outstanding
        for b in world.businesses.values()
        if b.loan is not None and (bank_id is None or b.loan.bank == bank_id)
    )
