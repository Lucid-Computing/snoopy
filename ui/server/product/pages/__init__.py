"""The page builders: one function a page, which returns one dataclass of ``views/``.

Each takes ``ctx`` and ``person`` first and reads a plan through ``context.open_plan``, which
passes it through ``access.view_of``. It gives None for what does not exist or is not for this
person, and raises ``context.Moved`` when the answer is at another address. It never raises
for what a reader typed."""
