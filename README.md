# faithconnect-db

PostgreSQL database schema, lookup entities, and table documentation for FaithConnect (Supabase).



\# faithconnect-db

PostgreSQL database schema, lookup entities, and table documentation for FaithConnect (Supabase).



\## Core Entity-Relationship Diagram



```mermaid

erDiagram

&#x20;   COUNTRY\_LOOKUP ||--o{ CITY\_LOOKUP : contains

&#x20;   PARTY ||--o{ PARTYROLEASSIGNMENT : holds

&#x20;   ROLE ||--o{ PARTYROLEASSIGNMENT : defines

&#x20;   PARTYROLEASSIGNMENT ||--o{ INDIVIDUAL\_COMPLIANCE : requires

