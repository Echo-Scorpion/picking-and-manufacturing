"""Small strict primitives shared by the public interfaces."""


class InputError(ValueError):
    """The input is missing a fact or violates a rule."""


class InfeasiblePlan(InputError):
    """The current assignment cannot finish. A different grouping may work."""


def require_feasible(condition, detail):
    if not condition:
        raise InfeasiblePlan(detail)


def require(condition, detail):
    if not condition:
        raise InputError(detail)


def record(value, path, allowed=None):
    require(isinstance(value, dict), f"{path} must be an object")
    if allowed is not None:
        extras = sorted(set(value) - set(allowed))
        require(not extras, f"{path} has unsupported fields {extras}")
    return value


def array(value, path, *, nonempty=False):
    require(
        isinstance(value, list) and (value or not nonempty),
        f"{path} must be {'a nonempty' if nonempty else 'an'} array",
    )
    return value


def integer(value, path, low=0, high=None):
    require(type(value) is int, f"{path} must be an integer")
    if low is not None:
        require(value >= low, f"{path} must be at least {low}")
    if high is not None:
        require(value <= high, f"{path} must be at most {high}")
    return value


def label(value, path):
    require(
        isinstance(value, str) and value.strip() and value.isprintable(),
        f"{path} must be nonblank printable text",
    )
    return value


def choice(value, allowed, path):
    require(value in allowed, f"{path} must be one of {', '.join(allowed)}")
    return value
