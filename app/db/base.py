# -*- coding: utf-8 -*-
"""SQLAlchemy declarative base for all ORM models.

Created on Wed May 20 19:54:06 2026
@author: jsharon
"""

from sqlalchemy.orm import declarative_base

# ==============================================================================
# ORM Metadata Registry
# ==============================================================================
# Shared declarative base used by every model in `app/models/` (e.g., Tenant,
# User) so SQLAlchemy collects all tables under one `Base.metadata` registry.
#
# Usage:
#     Inherit from `Base` when defining ORM models, and import all model
#     modules before calling `Base.metadata.create_all(bind=engine)` or
#     generating Alembic migrations.
#
# Maintenance note for graduates:
#     Keep this module free of engine/session imports to avoid circular
#     imports between `app/db/session.py` and `app/models/*.py`.
Base = declarative_base()