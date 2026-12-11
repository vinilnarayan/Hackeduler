"""Hackie: the read-only chat assistant.

Everything it can tell a person comes from ``lookups`` - fixed, read-only queries that run AS the signed-in user and return
only what that user's own screens would show. Two ways to turn a question into a lookup: ``rules`` (keywords, no AI, the default)
and ``ai`` (an AI model picks from the same lookups; switched on by an admin). Neither can create, change or delete anything.
"""
NAME = "Hackie"
