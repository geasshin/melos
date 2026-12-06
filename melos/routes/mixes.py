"""OWNER: lot « mix et suivi ».

GET  /api/mixes               → mixes.list_mixes (generates today's mixes when missing)
GET  /api/mixes/<id>          → mixes.mix_detail
POST /api/mixes/regenerate    → mixes.generate(app, today, force=True) → {"items": [...]}
"""
from __future__ import annotations
