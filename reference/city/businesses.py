"""Rules about shops and factories: fire, production, prices, wholesale, wages, cash cap,
spoilage, bankruptcy with liquidation, and the revenue window."""

from .bank import default_loan
from .chance import draw
from .citymap import EMPTY, nearest
from .constants import (
    BANKRUPT_AFTER,
    CASH_CAP,
    FACTORY_STOCK_MAX,
    FIRE_DAYS,
    FIRE_ODDS,
    HIGH_STOCK,
    LIQUIDATION_PRICE,
    LOW_STOCK,
    MIN_FACTORY_WORKERS,
    PRICE_MAX,
    PRICE_MIN,
    PRICE_STEP_PCT,
    RESTOCK_BELOW,
    SHOP_TARGET,
    SPOIL_PCT,
    UNITS_PER_WORKER,
    WHOLESALE_PRICE,
)
from .ledger import TREASURY, business_account, citizen_account
from .model import (
    BANKRUPT,
    FACTORY,
    SHOP,
    Business,
    Citizen,
    World,
    active_businesses,
    is_burning,
    is_open_shop,
    present_workers_of,
    workers_of,
)
from .pay import wage_today, withhold

# --- R29, step 1 ---


def fire(world: World) -> None:
    """R29, step 1: in one pass by id, yesterday's fire ends, then a new one may start."""
    for business in active_businesses(world):
        if business.fire_until > 0 and business.fire_until == world.day - 1:  # R29.1
            world.events.add(world.day, "fire_ended", building=business.id)
        if not is_burning(world, business) and fire_draw_hits(world, business):  # R29.2
            business.fire_until = world.day + FIRE_DAYS - 1
            world.events.add(world.day, "fire_started", building=business.id)


def fire_draw_hits(world: World, business: Business) -> bool:
    """R29.2 with G7: a fire starts when the draw is divisible by FIRE_ODDS."""
    return draw(world.seed, world.day, "fire", business.id) % FIRE_ODDS == 0


# --- R7, step 7 ---


def produce(world: World) -> None:
    """R7, step 7: a factory with enough present workers makes goods, up to its stock limit."""
    for factory in active_businesses(world, FACTORY):
        present = len(present_workers_of(world, factory))
        if present < MIN_FACTORY_WORKERS:
            continue
        made = min(present * UNITS_PER_WORKER, FACTORY_STOCK_MAX - factory.stock)
        factory.stock += made
        factory.produced += made


# --- R18, step 8 ---


def set_prices(world: World) -> None:
    """R18, step 8: low stock raises the price, high stock lowers it, by PRICE_STEP_PCT."""
    for shop in active_businesses(world, SHOP):
        assert shop.price is not None
        if shop.stock < LOW_STOCK:
            shop.price = min(PRICE_MAX, shop.price * (100 + PRICE_STEP_PCT) // 100)
        elif shop.stock > HIGH_STOCK:
            shop.price = max(PRICE_MIN, shop.price * (100 - PRICE_STEP_PCT) // 100)


# --- R8, step 9 ---


def restock_from_factories(world: World) -> None:
    """R8, step 9: an open shop low on stock buys once from the nearest factory with stock."""
    for shop in active_businesses(world, SHOP):
        if not is_open_shop(world, shop) or shop.stock >= RESTOCK_BELOW:
            continue
        candidates = [
            (factory.id, factory.tile)
            for factory in active_businesses(world, FACTORY)
            if not is_burning(world, factory) and factory.stock >= 1
        ]
        supplier_id = nearest(world, shop.tile, candidates)
        if supplier_id is None:
            continue
        supplier = world.businesses[supplier_id]
        shop_account = business_account(shop.id)
        cash = world.ledger.cash(shop_account)
        qty = min(SHOP_TARGET - shop.stock, supplier.stock, cash // WHOLESALE_PRICE)
        if qty < 1:
            continue
        world.ledger.transfer(
            world.day,
            shop_account,
            business_account(supplier.id),
            qty * WHOLESALE_PRICE,
            "wholesale",
        )
        supplier.stock -= qty
        supplier.sold += qty
        shop.stock += qty
        shop.bought += qty


# --- R10, R14, R17, step 11 ---


def hiring_order(worker: Citizen) -> tuple[int, int]:
    """R17: workers are paid in ascending (hired_day, citizen id)."""
    assert worker.hired_day is not None
    return (worker.hired_day, worker.id)


def pay_wages(world: World) -> None:
    """R10, R14 and R17, step 11: present workers are paid in hiring order while cash lasts."""
    for business in active_businesses(world):
        account = business_account(business.id)
        present = present_workers_of(world, business)
        present.sort(key=hiring_order)  # R17
        unpaid = 0
        for worker in present:
            wage = wage_today(world, worker)  # WAGE; from CR3 with rises, from CR4 less late cut
            gross = min(wage, world.ledger.cash(account))
            unpaid += wage - gross
            tax = withhold(world, worker, gross)  # R14
            world.ledger.transfer(
                world.day, account, citizen_account(worker.id), gross - tax, "wage"
            )
            world.ledger.transfer(world.day, account, TREASURY, tax, "income_tax")
        if unpaid > 0:
            world.events.add(world.day, "wages_short", building=business.id, amount=unpaid)


# --- R20, step 12 ---


def cap_cash(world: World) -> None:
    """R20, step 12: business cash above CASH_CAP goes to the treasury."""
    for business in active_businesses(world):
        account = business_account(business.id)
        excess = world.ledger.cash(account) - CASH_CAP
        if excess > 0:
            world.ledger.transfer(world.day, account, TREASURY, excess, "profit_tax")


# --- R19, step 15 ---


def spoil(world: World) -> None:
    """R19, step 15: a shop loses SPOIL_PCT of its stock, rounded up. Factories do not spoil."""
    for shop in active_businesses(world, SHOP):
        spoiled = (shop.stock * SPOIL_PCT + 99) // 100
        shop.stock -= spoiled
        shop.lost += spoiled


# --- R35, R36, step 16 ---


def check_bankruptcy(world: World) -> None:
    """R35, step 16: BANKRUPT_AFTER days in a row with cash 0 make a business bankrupt at once."""
    for business in active_businesses(world):
        if world.ledger.cash(business_account(business.id)) == 0:
            business.broke_days += 1
        else:
            business.broke_days = 0
        if business.broke_days >= BANKRUPT_AFTER:
            liquidate(world, business)


def liquidate(world: World, business: Business) -> None:
    """R36: stock, loan, cash, workers, tile, in this order."""
    sell_off_stock(world, business)  # R36.1
    if business.loan is not None:  # R36.2
        default_loan(world, business)
    account = business_account(business.id)  # R36.3
    world.ledger.transfer(world.day, account, TREASURY, world.ledger.cash(account), "liquidation")
    for worker in workers_of(world, business):  # R36.4, no event per worker
        # SPEC-AMBIGUITY: R36.4 clears job and hired_day but not commute, so a worker who walked
        # to this business today still gets the commute penalty in R24 (step 20). Literal reading.
        worker.job = None
        worker.hired_day = None
    business.status = BANKRUPT  # R36.5
    world.tiles[business.row][business.col] = EMPTY
    world.events.add(world.day, "bankrupt", building=business.id)


def sell_off_stock(world: World, business: Business) -> None:
    """R36.1: sell what the nearest working shop can pay for, destroy the rest."""
    if business.stock == 0:
        return
    candidates = [
        (shop.id, shop.tile)
        for shop in active_businesses(world, SHOP)
        if shop.id != business.id and not is_burning(world, shop)
    ]
    buyer_id = nearest(world, business.tile, candidates)
    qty = 0
    if buyer_id is not None:
        buyer = world.businesses[buyer_id]
        buyer_account = business_account(buyer.id)
        qty = min(business.stock, world.ledger.cash(buyer_account) // LIQUIDATION_PRICE)
        if qty >= 1:
            world.ledger.transfer(
                world.day,
                buyer_account,
                business_account(business.id),
                qty * LIQUIDATION_PRICE,
                "liquidation_sale",
            )
            buyer.stock += qty
            buyer.bought += qty
            business.sold += qty
    business.lost += business.stock - qty
    business.stock = 0


# --- R30, step 23 ---


def shift_revenue(world: World) -> None:
    """R30, step 23: drop the oldest day, append today's food and wholesale income."""
    for business in active_businesses(world):
        today = world.ledger.received_today(
            world.day, business_account(business.id), ("food", "wholesale")
        )
        business.revenue = business.revenue[1:] + [today]
