# faithconnect-db

PostgreSQL database schema, lookup entities, and table documentation for FaithConnect (Supabase).

## Core Entity-Relationship Diagram

```mermaid
erDiagram
    COUNTRY_LOOKUP ||--o{ CITY_LOOKUP : contains
    PARTY ||--o{ PARTYROLEASSIGNMENT : holds
    ROLE ||--o{ PARTYROLEASSIGNMENT : defines
    PARTYROLEASSIGNMENT ||--o{ INDIVIDUAL_COMPLIANCE : requires

