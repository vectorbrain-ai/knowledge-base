"""Knowledge base — base code of the scan computer.

One folder per layer (rebuild target picture 2); dependencies only downwards:
base → domain → config → storage / rules → render → tasks → flows → cli,
above them `addons` (add-ons; the core never imports from there).
"""
