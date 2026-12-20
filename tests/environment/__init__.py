"""Test environment with fault points — shared tools for all tests.

- `locations`: fresh locations per test (memory, work directory, log folder, file store with
  example cases) and the config as a file whose location is passed on as an argument.
- `fake_clock`: set clock (wall clock and monotonic clock separate), set file and folder times.
- `places`: abort at a named place, raise an error, do something beforehand or just record;
  traps that must not be reached.
- `access`: file or folder locked, folder not writable, memory or volume gone.
- `replace_program`: replacement for `claude` (and other external programs) that plays back
  given or recorded answers and records every call.
- `smtp_replace`: replacement for the mail server; records connections and mails, makes
  connecting or logging in fail. No mail leaves a test.
"""
