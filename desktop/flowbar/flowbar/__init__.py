"""Talky Flow Bar: the recording bar shown while Talky listens or writes (PySide6).

flow.py is the owner's implementation, unchanged. __main__.py only connects it to the Talky desktop app:
the app writes one JSON object per line to this process's standard input, and the bar answers on standard
output. See README.md for the protocol.
"""
