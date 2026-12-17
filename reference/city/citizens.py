"""Rules about citizens: hunger, jobs, commutes, meals, rent, happiness, departures, arrivals."""

from . import rent
from .chance import draw
from .citymap import make_trip, nearest, park_near, path, path_length
from .constants import (
    ARRIVAL_CASH_MAX,
    ARRIVAL_CASH_MIN,
    ARRIVAL_HAPPINESS,
    BUS_FARE,
    BUS_FROM,
    BUS_SPEED,
    BUS_WAIT,
    COMMUTE_CAP,
    DEPART_AFTER,
    EVICT_AFTER_MISSES,
    HAPPY_BASE,
    HOMELESS_PENALTY,
    HUNGER_MAX,
    HUNGER_PER_DAY,
    HUNGRY_ABOVE,
    MEAL_RELIEF,
    PARK_BONUS,
    PARK_RADIUS,
    RENT,
    RENT_PERIOD,
    SALES_TAX_PCT,
    UNHAPPY_BELOW,
    WALK_LIMIT,
)
from .ledger import OUTSIDE, TREASURY, business_account, citizen_account
from .model import (
    ACTIVE,
    DEPARTED,
    Citizen,
    World,
    active_businesses,
    active_citizens,
    home_has_free_place,
    home_tile,
    housed_citizens,
    is_burning,
    is_open_shop,
    job_places,
    workers_of,
)
from .stages import BUSES, RENT_DEBT


def raise_hunger(world: World) -> None:
    """R4, step 2: hunger = min(HUNGER_MAX, hunger + HUNGER_PER_DAY)."""
    for citizen in active_citizens(world):
        citizen.hunger = min(HUNGER_MAX, citizen.hunger + HUNGER_PER_DAY)


def take_jobs(world: World) -> None:
    """R5, step 3: a housed jobless citizen takes the nearest job with a free place."""
    for citizen in housed_citizens(world):
        if citizen.job is not None:
            continue
        candidates = [
            (business.id, business.tile)
            for business in active_businesses(world)
            if not is_burning(world, business)
            and len(workers_of(world, business)) < job_places(business)  # R23
        ]
        employer = nearest(world, home_tile(world, citizen), candidates)
        if employer is None:
            continue
        citizen.job = employer
        citizen.hired_day = world.day
        world.events.add(world.day, "hired", citizen=citizen.id, building=employer)


def go_to_work(world: World) -> None:
    """R6, step 4: present workers walk to work; everyone else has commute null."""
    citizens = active_citizens(world)
    for citizen in citizens:
        citizen.commute = None
        citizen.travel = None
    for citizen in citizens:
        if citizen.job is None:
            continue
        employer = world.businesses[citizen.job]
        if is_burning(world, employer):  # R29: no worker of a burning business is present
            continue
        tiles = path(world, home_tile(world, citizen), employer.tile)
        if tiles is None:  # R27: no path to work, not present
            continue
        length = path_length(tiles)
        if world.stage < BUSES:
            citizen.commute = length
        elif not travel_to_work(world, citizen, length):
            continue
        make_trip(world, tiles)


def travel_to_work(world: World, citizen: Citizen, length: int) -> bool:
    """R6 (CR4): a long way is a bus ride, if the buses run and the citizen has the fare.
    Otherwise a walk, if it is not too far. Returns False when the citizen stays home."""
    account = citizen_account(citizen.id)
    bus_runs = world.bus_off_day != world.day
    if length >= BUS_FROM and bus_runs and world.ledger.cash(account) >= BUS_FARE:
        world.ledger.transfer(world.day, account, TREASURY, BUS_FARE, "bus_fare")
        citizen.travel = "bus"
        citizen.commute = BUS_WAIT + (length + BUS_SPEED - 1) // BUS_SPEED
        return True
    if length <= WALK_LIMIT:
        citizen.travel = "walk"
        citizen.commute = length
        return True
    return False


def sales_tax(price: int) -> int:
    """R15: the tax inside a meal price."""
    return price * SALES_TAX_PCT // 100


def buy_meals(world: World) -> None:
    """R9 and R15, step 10: a hungry housed citizen buys one meal at the nearest open shop."""
    for citizen in housed_citizens(world):
        if citizen.hunger <= HUNGRY_ABOVE:
            continue
        candidates = [
            (shop.id, shop.tile)
            for shop in active_businesses(world, "shop")
            if is_open_shop(world, shop) and shop.stock >= 1
        ]
        home = home_tile(world, citizen)
        shop_id = nearest(world, home, candidates)
        if shop_id is None:
            continue
        shop = world.businesses[shop_id]
        assert shop.price is not None
        account = citizen_account(citizen.id)
        if world.ledger.cash(account) < shop.price:  # R9.2: cannot pay, nothing happens
            continue
        tax = sales_tax(shop.price)
        world.ledger.transfer(
            world.day, account, business_account(shop.id), shop.price - tax, "food"
        )
        world.ledger.transfer(world.day, account, TREASURY, tax, "sales_tax")
        citizen.hunger = max(0, citizen.hunger - MEAL_RELIEF)
        shop.stock -= 1
        shop.sold += 1
        tiles = path(world, home, shop.tile)
        assert tiles is not None
        make_trip(world, tiles)


def is_rent_day(day: int) -> bool:
    """R11: rent is due on days divisible by RENT_PERIOD."""
    return day % RENT_PERIOD == 0


def collect_rent(world: World) -> None:
    """R11 and R22, step 14 on rent days: pay in full, or miss and maybe be evicted."""
    if world.stage >= RENT_DEBT:  # CR1 replaces both rules
        rent.collect(world)
        return
    if not is_rent_day(world.day):
        return
    for citizen in housed_citizens(world):
        account = citizen_account(citizen.id)
        if world.ledger.cash(account) >= RENT:
            world.ledger.transfer(world.day, account, TREASURY, RENT, "rent")  # R11
            citizen.missed_rent = 0
        else:
            miss_rent(world, citizen)  # R22


def miss_rent(world: World, citizen: Citizen) -> None:
    """R22: count the miss; at EVICT_AFTER_MISSES in a row the citizen is evicted."""
    home = citizen.home
    citizen.missed_rent += 1
    world.events.add(world.day, "rent_missed", citizen=citizen.id, building=home)
    if citizen.missed_rent >= EVICT_AFTER_MISSES:
        world.events.add(world.day, "evicted", citizen=citizen.id, building=home)
        # SPEC-AMBIGUITY: R22 clears home, job and hired_day but not commute. An evicted citizen
        # who worked today keeps today's commute, so R24 in step 20 subtracts both the commute and
        # HOMELESS_PENALTY. Literal reading kept: commute is not touched here.
        citizen.home = None
        citizen.job = None
        citizen.hired_day = None
        citizen.missed_rent = 0


def happiness_formula(world: World, citizen: Citizen) -> int:
    """R24: the happiness of one citizen, from hunger, commute, home and parks."""
    h = HAPPY_BASE
    h -= citizen.hunger // 2
    if citizen.commute is not None:
        h -= min(citizen.commute, COMMUTE_CAP)
    if citizen.home is None:
        h -= HOMELESS_PENALTY
    elif park_near(world, world.homes[citizen.home], PARK_RADIUS):
        h += PARK_BONUS
    return max(0, min(100, h))


def update_happiness(world: World) -> None:
    """R24, step 20: set happiness, then count unhappy days in a row."""
    for citizen in active_citizens(world):
        citizen.happiness = happiness_formula(world, citizen)
        if citizen.happiness < UNHAPPY_BELOW:
            citizen.unhappy_days += 1
        else:
            citizen.unhappy_days = 0


def depart_unhappy(world: World) -> None:
    """R37, step 21: a citizen unhappy for DEPART_AFTER days leaves and takes all cash outside."""
    for citizen in active_citizens(world):
        if citizen.unhappy_days < DEPART_AFTER:
            continue
        account = citizen_account(citizen.id)
        if world.stage >= RENT_DEBT and citizen.rent_debt > 0:  # R37 (CR1): the debt first
            written_off = rent.pay_arrears(world, citizen)
            citizen.rent_debt = 0
            if written_off > 0:
                world.events.add(
                    world.day, "debt_written_off", citizen=citizen.id, amount=written_off
                )
        cash = world.ledger.cash(account)
        world.ledger.transfer(world.day, account, OUTSIDE, cash, "departure")
        world.events.add(world.day, "departed", citizen=citizen.id, amount=cash)
        citizen.status = DEPARTED
        citizen.home = None
        citizen.job = None
        citizen.hired_day = None
        citizen.rent_due = None


def first_home_with_free_place(world: World) -> int | None:
    """R38: the home with the lowest id that has a free place."""
    for home_id in sorted(world.homes):
        if home_has_free_place(world, home_id):
            return home_id
    return None


def arrival_cash(world: World, citizen_id: int) -> int:
    """R38 with G7: between ARRIVAL_CASH_MIN and ARRIVAL_CASH_MAX, both included."""
    spread = ARRIVAL_CASH_MAX - ARRIVAL_CASH_MIN + 1
    return ARRIVAL_CASH_MIN + draw(world.seed, world.day, "arrival", citizen_id) % spread


def admit_arrival(world: World) -> None:
    """R38, step 22: at most one citizen arrives when the city is happy and has room."""
    citizens = active_citizens(world)
    n = len(citizens)
    if n == 0:
        return
    if sum(c.happiness for c in citizens) // n < ARRIVAL_HAPPINESS:
        return
    home_id = first_home_with_free_place(world)
    if home_id is None:
        return
    citizen = Citizen(
        id=world.next_citizen_id,
        status=ACTIVE,
        home=home_id,
        job=None,
        hired_day=None,
        hunger=0,
        happiness=0,
        commute=None,
        missed_rent=0,
        unhappy_days=0,
        rent_due=rent.first_rent_day(world.day) if world.stage >= RENT_DEBT else None,
    )
    world.next_citizen_id += 1
    world.citizens[citizen.id] = citizen
    cash = arrival_cash(world, citizen.id)
    world.ledger.transfer(world.day, OUTSIDE, citizen_account(citizen.id), cash, "arrival")
    citizen.happiness = happiness_formula(world, citizen)
    world.events.add(world.day, "arrived", citizen=citizen.id, building=home_id, amount=cash)
