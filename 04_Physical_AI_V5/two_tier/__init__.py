"""Two-tier edge/cloud control plane (software reference).

Implements the boundaries of the two-tier architecture design: the cloud tier
plans, simulates and publishes signed, expiring, structured task graphs; the
edge tier verifies, re-checks against the site and holds final authority to
approve, reject and execute. The cloud tier can never issue joint commands.

The planners are rule-based stand-ins for the 30B and 7B models. See README.md.
"""
