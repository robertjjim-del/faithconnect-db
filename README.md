# faithconnect-db

PostgreSQL database schema, lookup entities, and table documentation for **FaithConnect** (`wesormuqtuabidhlidhs` on Supabase).

## Schema Overview

The `public` schema contains **41 tables** grouped into five functional domains:

- **Tenant & Access Control (`tenant`, `user_tenants`, `userapp`, `userapp_request`, `password_reset_tokens`, `userpartymapping`)** — Multi-tenant isolation, system accounts, and role-based access mappings.
- **Party, Relationships & Faith Profiles (`party`, `partyrelationship`, `party_religiousprofile`, `partyroleassignment`, `partymode_of_contact`, `party_directorychoice`, `party_changerequest`, `party_notduplicate`, `party_merge`, `ref_partytype`, `ref_relationshiptype`, `ref_role`, `ref_religion`, `religious_denomination`, `partycontacttype`, `ref_status`)** — Organizations, faith bodies, trusts, charities, individuals, hierarchies, roles, contact endpoints, and lifecycle statuses.
- **Services, Schedules & Rota Assignments (`partyservice`, `partyserviceschedule`, `activitiesassignment`, `activityassignment_individual`, `activityassignment_offer`, `guest`, `activityassignment_guest`, `ref_servicetype`, `ref_dayofweek`, `ref_timeslot`, `ref_activitytype`)** — Recurring services, weekly schedules, time slots, activity slots, and individual rota/volunteer assignments.
- **Compliance & Vetting (`individual_compliance`, `ref_compliancechecktype`, `ref_individual_compliancecheck`)** — Vetting checks (DBS, safeguarding, right to work) and check levels tied to role assignments.
- **Locations & Addresses (`address`, `pincode_lookup`, `city_lookup`, `state_lookup`, `country_lookup`)** — Country, state/region, city, postcode/pincode lookups, and physical addresses.

---

## Key User Flows & UI / Developer Handoff

1. **Tenant & Organization Onboarding (`tenant` -> `party` -> `party_religiousprofile` -> `address` / `partymode_of_contact`)** — Create a `tenant` workspace, register the primary faith body or charity in `party` (with `partytypeid` and `operation_status`), and capture governance/registration details in `party_religiousprofile` alongside contact channels (`partymode_of_contact`) and location fields (`country_lookup` -> `state_lookup` -> `city_lookup` -> `pincode_lookup` -> `address`).
2. **Hierarchy & Affiliation Management (`partyrelationship` + `ref_relationshiptype`)** — Link parent and child organizations (e.g., Diocese -> Church, Trust -> Branch) over effective date ranges (`validfromdate`, `validtodate`).
3. **Member, Leader & Volunteer Role Assignment (`party` -> `partyroleassignment` + `ref_role`)** — Assign individuals (`party`) to ministry or governance roles over a `startdate`–`enddate` window.
4. **Compliance & Safeguarding Tracking (`partyroleassignment` -> `individual_compliance`)** — Track vetting checks (`DBS`, `Safeguarding Training`, `Right to Work`) per role assignment with `issuedate`, `expirydate`, `issuingauthority`, `checkleveld`, and `statusid`.
5. **Service Scheduling & Volunteer Rota (`partyservice` -> `partyserviceschedule` -> `activitiesassignment` -> `activityassignment_individual`)** — Define recurring services, weekly schedules (`ref_dayofweek` + `ref_timeslot`), activity slots (`ref_activitytype`), and individual assignments by `assignmentdate`.
6. **App Login & Role-Based Permissions (`userapp` -> `userpartymapping` + `ref_role`)** — Map authenticated users (`userapp`) to `party` records with a role. `ref_role` is the only role table.
7. **Family Directory (`party` -> `partyrelationship` + `party_directorychoice`)** — Each family member has a `party` record (type Individual), with or without a login. "Wife Of" and "Child Of" links read from `child_party` to `parent_party`, with one "Child Of" row per parent. Only people with `islisted` true and the status Active may be shown. A row in `party_changerequest` can hide more, but never show more. Show an address only when the husband and the wife both have `showaddress` true, and only the `directoryname` (first name) of anyone with `isunder18` true. Do not list anyone whose `isunder18` is empty.
8. **UI Dropdown & Reference Data Rule** — Drive dropdowns and status badges dynamically from `ref_*` and `*_lookup` tables rather than hardcoding enum values in frontend code.

---

## Entity-Relationship Diagrams (by Domain)

### 1. Tenant & Access Control

```mermaid
erDiagram
    TENANT ||--o{ PARTY : scopes
    TENANT ||--o{ USER_TENANTS : has_members
    USERAPP ||--o{ USER_TENANTS : belongs_to
    USERAPP ||--o{ PASSWORD_RESET_TOKENS : requests
    USERAPP ||--o{ USERPARTYMAPPING : maps
    PARTY ||--o{ USERPARTYMAPPING : grants_access
    TENANT {
        uuid tenantid PK
        varchar tenantname
        text slug
        text logo_url
        int statusid
    }
    USER_TENANTS {
        uuid userid PK
        uuid tenantid PK
        int role_id
    }
    PASSWORD_RESET_TOKENS {
        bigint token_id PK
        uuid userid
        varchar token_hash
        timestamptz expires_at
        timestamptz used_at
    }
    USERAPP {
        uuid userid PK
        text username
        text status
    }
    USERPARTYMAPPING {
        uuid userid PK
        int partyid PK
        int role_id
    }
```

### 2. Party, Relationships & Faith Profiles
```mermaid
erDiagram
    REF_STATUS ||--o{ PARTY : operation_status
    REF_PARTYTYPE ||--o{ PARTY : classifies
    PARTY ||--o{ PARTY_RELIGIOUSPROFILE : has_profile
    REF_RELIGION ||--o{ RELIGIOUS_DENOMINATION : groups
    RELIGIOUS_DENOMINATION ||--o{ PARTY_RELIGIOUSPROFILE : defines
    PARTY ||--o{ PARTYRELATIONSHIP : parent_party
    PARTY ||--o{ PARTYRELATIONSHIP : child_party
    REF_RELATIONSHIPTYPE ||--o{ PARTYRELATIONSHIP : categorizes
    PARTY ||--o{ PARTYROLEASSIGNMENT : assigned_to
    REF_ROLE ||--o{ PARTYROLEASSIGNMENT : defines_role
    PARTY ||--o{ PARTYMODE_OF_CONTACT : has_contact
    PARTY ||--o| PARTY_DIRECTORYCHOICE : agreed_to_show
    PARTY ||--o| PARTY_CHANGEREQUEST : change_waiting
    PARTY ||--o{ PARTY_NOTDUPLICATE : not_the_same_as
    PARTY ||--o{ PARTY_MERGE : merged_into
    PARTYCONTACTTYPE ||--o{ PARTYMODE_OF_CONTACT : categorizes_contact
```
### 3. Services, Schedules & Rota Assignments
```mermaid
erDiagram
    PARTY ||--o{ PARTYSERVICE : offers
    REF_SERVICETYPE ||--o{ PARTYSERVICE : classifies_service
    PARTYSERVICE ||--o{ PARTYSERVICESCHEDULE : scheduled_in
    REF_DAYOFWEEK ||--o{ PARTYSERVICESCHEDULE : on_day
    REF_TIMESLOT ||--o{ PARTYSERVICESCHEDULE : during_slot
    PARTYSERVICESCHEDULE ||--o{ ACTIVITIESASSIGNMENT : generates_slot
    PARTY ||--o{ ACTIVITIESASSIGNMENT : hosts_activity
    REF_ACTIVITYTYPE ||--o{ ACTIVITIESASSIGNMENT : defines_activity
    ACTIVITIESASSIGNMENT ||--o{ ACTIVITYASSIGNMENT_INDIVIDUAL : staffs
    PARTY ||--o{ ACTIVITYASSIGNMENT_INDIVIDUAL : individual_assigned
    TENANT ||--o{ GUEST : has_guests
    GUEST ||--o{ ACTIVITYASSIGNMENT_GUEST : guest_assigned
    ACTIVITIESASSIGNMENT ||--o{ ACTIVITYASSIGNMENT_GUEST : staffs
```
### 4. Compliance & Vetting
```mermaid
erDiagram
    PARTYROLEASSIGNMENT ||--o{ INDIVIDUAL_COMPLIANCE : requires_vetting
    REF_COMPLIANCECHECKTYPE ||--o{ INDIVIDUAL_COMPLIANCE : check_type
    REF_INDIVIDUAL_COMPLIANCECHECK ||--o{ INDIVIDUAL_COMPLIANCE : check_level
    REF_STATUS ||--o{ INDIVIDUAL_COMPLIANCE : compliance_status
```
### 5. Locations & Addresses
```mermaid
erDiagram
    COUNTRY_LOOKUP ||--o{ STATE_LOOKUP : contains_state
    COUNTRY_LOOKUP ||--o{ CITY_LOOKUP : contains_city
    STATE_LOOKUP ||--o{ CITY_LOOKUP : maps_city
    CITY_LOOKUP ||--o{ PINCODE_LOOKUP : maps_pincode
    PINCODE_LOOKUP ||--o{ ADDRESS : locates_address
    PARTY ||--o{ ADDRESS : has_address
```

## Complete Table Reference (41 Tables)

| Domain | Table | Purpose |
| :--- | :--- | :--- |
| Tenant & Access | `tenant` | Top-level tenants (`tenantid`, `tenantname`, `createddate`, `slug`, `logo_url`, `statusid`), and the church's sign-up code (`joincode`, `joinopen`). |
| Tenant & Access | `user_tenants` | Links `userapp` accounts to `tenant` records with a role from `ref_role`. |
| Tenant & Access | `userapp` | System user accounts (`userid`, `username`, `status`, login/create timestamps). |
| Tenant & Access | `userapp_request` | Logins an admin has not decided about yet, because the person may be in the church already, and people who registered with the church's QR code. Those have a hashed `password` and `emailconfirmed`. |
| Tenant & Access | `password_reset_tokens` | Hashed, expiring password-reset tokens per `userapp` account. |
| Tenant & Access | `userpartymapping` | Links `userapp` accounts to `party` records, with a role from `ref_role`. |
| Party & Faith | `party` | Core organizations, faith bodies, trusts, charities, and individuals. |
| Party & Faith | `party_religiousprofile` | Faith, governance, mission, and registration identifiers (charity, CIC, trust). The denomination is optional. |
| Party & Faith | `partyrelationship` | Parent-child party relationships with effective date ranges (`validfromdate`, `validtodate`). |
| Party & Faith | `partyroleassignment` | Role assignments for parties over a date range (`startdate`, `enddate`). |
| Party & Faith | `partymode_of_contact` | Contact values (email, phone, mobile, website, social) and primary flag. |
| Party & Faith | `party_changerequest` | What a member asked to change about someone in their family, or to remove them, until an admin decides. |
| Party & Faith | `party_directorychoice` | What each person agreed to show in the family directory, who agreed and when. No row means not listed. |
| Party & Faith | `party_notduplicate` | Pairs of people who look alike and are two people, so that no admin is asked again. |
| Party & Faith | `party_merge` | A note of each record that was merged into another, by whom and when. |
| Party & Faith | `ref_partytype` | Lookup of party classifications (Church, Mosque, Temple, Charity, Trust, Diocese, Individual). |
| Party & Faith | `ref_relationshiptype` | Lookup of relationship types (Belongs to, Under Authority Of, Branch Of, Affiliated With). |
| Party & Faith | `ref_role` | Lookup of organizational, ministry, and governance roles. |
| Party & Faith | `ref_religion` | Lookup of religions and non-religious classifications. |
| Party & Faith | `religious_denomination` | Lookup of denominations linked to a `religionid`. |
| Party & Faith | `partycontacttype` | Lookup of contact methods (Email, Phone, Mobile, Website, Fax, Social Media, Postal Address). |
| Party & Faith | `ref_status` | Lookup of lifecycle statuses (Active, Inactive, Pending, Suspended, Closed, Archived, Draft). |
| Services & Rota | `partyservice` | Services or recurring programs offered by a party. |
| Services & Rota | `partyserviceschedule` | Schedule entries linking a service to days of the week and time slots, with optional first and last dates. Special services have one date and can have their own name. |
| Services & Rota | `activitiesassignment` | Planned activity slots tied to a party, service, and service schedule, with an optional last date. |
| Services & Rota | `activityassignment_individual` | Individual assignments to an activity slot on a specific `assignmentdate`. |
| Services & Rota | `activityassignment_offer` | Offers by members to do an activity slot on a specific `assignmentdate`, and the answer of an admin. |
| Services & Rota | `guest` | People from outside the church who can be put on its rota, with where they come from and a phone number only admins see. They have no login and no `party` record. |
| Services & Rota | `activityassignment_guest` | Guests who do an activity slot on a specific `assignmentdate`. |
| Services & Rota | `ref_servicetype` | Lookup of service types (Sunday Worship, Daily Prayer, Youth Service, Bible Study, Festival Service). |
| Services & Rota | `ref_dayofweek` | Lookup of days of the week (Monday through Sunday). |
| Services & Rota | `ref_timeslot` | Lookup of recurring time slots (`starttime`, `endtime`, `timeslotlabel`). |
| Services & Rota | `ref_activitytype` | Lookup of activity/rota types (Speaker, Welcome/Rota Team, Tea Preparation, Song Team). |
| Compliance | `individual_compliance` | Vetting/compliance records (DBS, safeguarding, right to work) with issue and expiry dates. |
| Compliance | `ref_compliancechecktype` | Lookup of compliance check categories. |
| Compliance | `ref_individual_compliancecheck` | Lookup of vetting check levels (Basic, Standard, Enhanced). |
| Locations | `address` | Physical street addresses of a `party`, linked to postcode/city/state/country lookup values. |
| Locations | `pincode_lookup` | Lookup of postcodes/pincodes mapped to city, state, and country. |
| Locations | `city_lookup` | Cities mapped to state and country. Towns that people type are added here. |
| Locations | `state_lookup` | Lookup of states or regions mapped to country. |
| Locations | `country_lookup` | Every country, for the Country field in addresses. The codes are ISO 3166, except UK. |

---

## Start on a Windows PC

Double-click **Start FaithConnect.bat**. It stops copies that are still running, switches to `main` and gets the newest version, installs new packages, starts the backend and the app, and opens the app in the browser at the address that phones on the same Wi-Fi can use. Close its window to stop FaithConnect. If a step fails, it says why and starts nothing.

It needs Git, a `.venv` folder in the project and the `.env` file. The steps are in `scripts/start_app.py`. The backend runs without `--reload`, so double-click again after you change its code.

## Admin Accounts

Only a logged-in admin can create accounts through `POST /register`. Each new account is linked to that admin's own church in `user_tenants` and to a person in `party`. An admin is a user whose row in `user_tenants` has the "Platform Admin" role. To create the first admin of a new database, or to make an existing account an admin, run this from the project root on a computer that has the `.env` file:

```
python -m app.create_admin --username you@example.com
```

New accounts get the "Member" role, which gives no admin access.

In the app, admins can list the members of their own church, change a member's role, and deactivate or reactivate an account. The routes are in `app/api/members.py`. An admin cannot change their own role or status, and cannot deactivate someone who also belongs to another church, because the account status is shared by all of a person's churches. For them the app shows **Remove from this church** instead (`DELETE /admin/members/{user_id}`):

- It ends their access to this church at once. Their login, password and other churches stay the same.
- Their `party` record, past rotas, family links and safeguarding checks stay, but the record becomes Inactive and loses its login. They leave the directory, with any children they agreed for, and their coming rota jobs and offers are deleted. Their roles end the day before.
- If they register again with the QR code, the admin is asked whether it is the same person, and a yes brings the old record back.
- Someone who belongs only to this church is deactivated instead. Admins cannot remove themselves, so a church always keeps an admin.

## Family Directory

Members open **Church directory** to search for people in their own church, and **My directory listing** to choose what others see of them. In **My family** they add their husband or wife, children, father, mother, brothers, sisters and other relatives. The last five are adults only, linked from the member who added them ("Father Of" to "Relative Of", with `relationname` for another relative), and are not shown on the family's page in the directory. A person added there has `party.operation_status` Pending, and only their family and the admins see them until an admin approves them in **Family requests**. Declining deletes what was entered. Members can also ask to change or remove someone approved, which waits in `party_changerequest` for an admin. What they take off the directory is hidden at once, and anything new is shown only after approval. Admins can add, change and remove family members themselves, with or without an app login, from a member's **Family and directory** or from the family's page in the directory. The routes are in `app/api/directory.py`, the rules in `app/services/directory.py` and the screens in `mobile_app/directory_screens.py`.

- Nobody is listed until they agree. For someone without a login, the admin records how and when they agreed. Someone with a login chooses for themselves, and an admin can only hide them.
- Under 18s appear by first name only, on their parents' page, and only if a parent agreed. Their contact details are not stored.
- A new login gets its `party` record at once. An older login may get it the first time its family or listing is saved. A person in two churches has one record in each.
- In an address, the country is chosen from `country_lookup`, which has every country (from [GeoNames](https://www.geonames.org), CC BY 4.0), and the town and postcode are typed. The rules are in `app/services/places.py`, and the same fields are in the church details.
- A typed town that is in `city_lookup` for that country uses that row. Any other is added there with the region OTHER. Postcodes are added to `pincode_lookup` as they are entered, and can be left out in countries that have none.
- A new address starts with the country of the church. Addresses outside the United Kingdom are shown with their country.

## One Record for Each Person

Someone can be added to a family first and get a login later. So that they are not entered twice, the app compares names, mobiles, emails and addresses, and an admin decides. It never joins two people by itself. The routes are in `app/api/duplicates.py`, the matching rules in `app/services/matching.py`, the rest in `app/services/duplicates.py` and `app/services/logins.py`, and the screens in `mobile_app/duplicate_screens.py`.

| Match | Shown as |
| :--- | :--- |
| Same or similar name, and the same mobile or email | Very likely the same person |
| Same or similar name, and the same address | Probably the same person |
| Same or similar name only | Possible match, please check |
| Another name, but the same mobile, email or address | May be family. Shown only while a login is created. |

- **Add a login** looks for a match before it creates a login. The admin connects the login to the person who is there, creates a new person, or decides later, which keeps the login in `userapp_request`.
- **Possible duplicates** lists people who may be entered twice. It is worked out each time, so it follows every change. "Different people" is remembered in `party_notduplicate`.
- **Merging** keeps the older record. The family, roles, checks and rota move to it, and `party_merge` says who merged them. If both have a login, the admin chooses one and the other is deactivated. A merge can't be undone in the app, and it never shows more in the directory than was agreed.
- **Invite to app**, on a person's record, creates a login that is connected from the start. People without a login are under **People with logins**, **No login**.
- Someone whose details were entered by others is asked to check them when they first sign in (`needsconfirming` in `party_directorychoice`). From then on, only they can change them.
- The admin types a temporary password for each new member and shares it with them. To email new members a link to choose their own password instead, which works for 7 days, set `INVITE_BY_EMAIL=true` in `.env`, together with the mail settings under Password Reset.

## Register by QR Code

An admin turns on **Accept new sign-ups** under **Invite by QR code**, and shares the code on WhatsApp or on the church screen. It opens `/join/<code>` in the app, which says which church it is for. People enter their name, email, mobile and a password. They can sign in, with their email address as username, only after an admin approves them under **New sign-ups**. The routes are in `app/api/signups.py`, the rules in `app/services/signups.py`, and the screens in `mobile_app/signup_screens.py` (admins) and `mobile_app/join_screens.py` (the public page).

- The app checks that the email address is written correctly and that its domain receives email. If `SMTP_HOST` is set, it also sends a 6-digit code, and nothing is stored until the person enters it. Without `SMTP_HOST` there is no code, and the admin sees **Email confirmed: No**.
- People leave the page to read the code, and a phone may close it meanwhile. So the browser keeps what they entered for up to an hour, or until they are done. It never keeps the password, which they type again if the page was closed before they asked for a code.
- Before approving, the admin is asked about everyone in the church with a similar name or the same mobile or email, as under **Add a login**.
- The page never says that an address has a login already, unless a code has shown that it is theirs. The owner is told by email, and the admin in the list.
- Someone who has a login at another church registers in the same way. After the approval that login, with its own password, opens both churches. The password typed on the page is not used. When they sign in, the app asks which church to open (`mobile_app/church_choice.py`), and **Change church** in the menu opens the other one (`POST /switch-church`).
- Under 18s can't register. Everyone gets the "Member" role.
- **Make a new code** stops the old one at once.
- The code holds the address the admin has open. A code made at `localhost` works only on that computer, so open the app at an address phones can reach first.
- `APP_URL` is the address of the app that is used in the emails. On Render it is not needed.

## Services and Rotas

Admins open **Services and rota** to add services, the jobs each one needs, and who does each job on which date. Members see their own dates in **My rota**, and everyone's in **Services**. The routes are in `app/api/rota.py` and the rules in `app/services/rota.py` and `app/services/volunteering.py`. The screens for admins are in `mobile_app/rota_screens.py` and `mobile_app/services_page.py`, and those for members in `mobile_app/member_rota.py` and `mobile_app/my_rota.py`.

- `startdate` and `enddate` in `partyserviceschedule`, and `enddate` in `activitiesassignment`, say when a service or job starts and stops. Stopping one keeps its past rotas, and a rota from the past can't be changed.
- A service repeats every week, or is special (`isspecial`) and takes place once, on its `startdate`. Choosing several dates adds a special service for each one, with its own times and rota.
- `servicename` is a name of the church's own, such as Christmas Service. If it is empty, the name comes from `ref_servicetype`.
- An end that is earlier than the start is on the next day, such as 23:00 to 00:15.
- Every screen has the same menu, in `mobile_app/menu.py`: at the left on a computer (from 900 pixels wide), and a bar at the bottom on a phone. The home screen, in `mobile_app/home_screen.py`, shows members their next job and what is coming up, and shows admins what needs them first.
- Admins and members have the same calendar of services, by week or by month, in `mobile_app/service_calendar.py`. On a computer it shows seven days side by side, with the rota of the chosen service under it. For admins the same service at the same time on several days is one entry in the list of services, and **Edit jobs** changes all its days.
- The calendar and the time picker are in `mobile_app/calendar_fields.py`. A time that is not in `ref_timeslot` is added when an admin enters it.
- **My rota** is a calendar of the member's own jobs and offers. **Family rota** is the same calendar with the jobs of the member's family, and a switch to include the member's own. Both are in `mobile_app/my_rota.py`, read `GET /my-rota`, and share `mobile_app/calendar_view.py`. The next job is always at the top. `GET /my-rota` starts today, or on an earlier date with `since`.
- People waiting for approval can't be chosen. Someone with two jobs at one service gets a warning.
- Under 18s, with or without a login, can be chosen only for a job an admin has opened to them (`openunder18` in `activitiesassignment`), on **Choose person**, in the job's menu or in **Edit jobs**. They can't be given a role. The app does not know which jobs need a DBS check, so the admin decides.
- A parent linked by "Child Of" sees the child's jobs in **Family rota** and accepts or declines each one (`isaccepted`, `answereddate` and `answeredby` in `activityassignment_individual`). They can change it until the day. A declined job counts as not filled. If no parent has a login, the rota tells the admin to ask them.
- Adults can say in the app that they can't do a job. They have to give a reason (`declinenote`), and so do parents. A declined job waits under **Needs your answer** on the admins' Services page until an admin chooses someone else or takes the person off. The home screen shows what waits, and the menu counts it. No email is sent.
- A member can say that an adult in their family who has no login can't do a job. Once that person has a login (a row in `userpartymapping`), only they answer (`has_login` in the answer of `GET /my-rota`). The member still sees their jobs, with those they declined marked "Declined" but not the reason.
- Two adults who each have a login see each other's jobs in **Family rota** only when both agreed, whichever of them added the other. The answers are in `isparentsharing` and `ischildsharing` in `partyrelationship`. A member who adds someone agrees by doing so. The other is asked on the home screen and in **My family**, where either can stop it. If an admin links them, both are asked. A husband and wife are not asked and always see each other's jobs.
- Members can offer to do a job that nobody does, if an admin opened it with **Volunteers** in **Edit jobs** (`opentovolunteers` in `activitiesassignment`). A new job is closed. An offer is a row in `activityassignment_offer`, and the member is on the rota only once an admin approves it. Someone under 18 can't offer.
- Members see the full names of adults who serve, and only the first name of someone under 18. Apart from the family in **Family rota**, only admins see who declined. Only admins see offers and the messages.
- A visiting speaker, or anyone else from outside the church, is a guest: **Choose person**, **Add a guest**. They never register, and are not in the directory, in **People with logins** or among the people who can have a role. Members see the name and where they come from, such as "John Mathew (guest)", and only admins see the phone number. The church keeps its guests, so next time the admin taps the name. The pencil beside it changes or removes a guest. Removing one deletes the phone number, and rotas from the past keep the name. The routes are in `app/api/guests.py` and the rules in `app/services/guests.py`.
- Guests can't do the jobs that need safeguarding checks (`allowsguests` false in `ref_activitytype`): the children's groups and Safeguarding Officer.
- The rota warns when only under 18s, or only under 18s and guests, are serving at a service. Someone whose age was never recorded counts as an adult.
- Members see the names of people doing the same job on the same date, including people who are not in the directory, but no contact details.

## Church Details, Roles and Safeguarding Checks

Only admins see these, for their own church. The routes are in `app/api/church.py` and `app/api/serving.py`.

- **Church details** belong to the church's own `party` record. It is created the first time an admin saves, if it is missing.
- **Roles** in `partyroleassignment`, such as Pastor, say how someone serves. They give no access to the app, which comes from `user_tenants`.
- **Safeguarding checks** each belong to a role. The app works out Active, Pending or Expired from the dates, because nobody updates `statusid` when a check runs out. Certificates and certificate numbers are not stored.

## Password Reset

1. The member taps **Forgot Password** in the app and enters their email address.
2. They get an email with a link that works once and expires in 30 minutes.
3. The link opens the app in the browser on the "Choose a new password" page.
4. After saving, they are signed in and see their home screen.

The link needs the app running in the browser: `python mobile_app/mobile_app.py --web`. Settings in `.env`:

| Setting | Meaning |
| :--- | :--- |
| `SMTP_HOST`, `SMTP_PORT` | Mail server, for example `smtp.gmail.com` and `587`. Without `SMTP_HOST` no email is sent, and the link is written to the backend log instead. |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | Mail account. Gmail needs an app password, not the normal one. |
| `MAIL_FROM` | Sender address shown in the email. |
| `RESET_LINK_BASE_URL` | Page the link opens. Default `http://127.0.0.1:8550/reset-password`, which works only on the computer that runs the app. |
| `RESET_TOKEN_EXPIRE_MINUTES` | How long the link works. Default `30`. |

After 10 wrong passwords in 15 minutes, an account has to wait before the next try. A new password from a reset link works straight away. Reset emails are limited to 5 an hour for each account. There are also limits for each internet address, in `app/core/rate_limit.py`.

## Hosting on Render

`python -m app.web` runs the backend and the app as one web service. The app opens at `/` and the backend answers under `/api`. `render.yaml` holds the settings for [Render](https://render.com), in the Frankfurt region.

1. In the [Render dashboard](https://dashboard.render.com), choose **New**, then **Blueprint**, and connect this repository.
2. Render asks for `DATABASE_URL`. Use the **Session pooler** address from **Connect** in Supabase. Its host ends in `pooler.supabase.com`. The direct address does not work from Render, which has no IPv6. Type it into Render only, never into a file in this repository.
3. Click **Deploy Blueprint**. When the service is live, open its web address and sign in.

It uses Render's free plan, which needs no bank card. If Render asks for one, stop and check that `plan` in `render.yaml` is still `free`. The free service sleeps after 15 minutes without visitors and takes about a minute to wake.

### Email on the free plan

Without a mail server, **Forgot Password** says that reset emails are not switched on, and people who register get no code. The free plan blocks ports 25, 465 and 587, so use a mail service that accepts port 2525. [Brevo](https://www.brevo.com) lists that port, and its free plan sends 300 emails a day. A password reset email sent this way from Render arrived on 2026-12-26. Under **Environment** in Render, add:

| Setting | Value for Brevo |
| :--- | :--- |
| `SMTP_HOST` | `smtp-relay.brevo.com` |
| `SMTP_PORT` | `2525` |
| `SMTP_USERNAME` | The login shown under **SMTP** in [Brevo's SMTP settings](https://app.brevo.com/settings/keys/smtp). It is not always your own email address. |
| `SMTP_PASSWORD` | An SMTP key from the same page, not an API key. |
| `MAIL_FROM` | A sender that is verified in Brevo. |

The app always encrypts the connection (STARTTLS), and sends nothing if the mail server refuses that. If Brevo answers "Unauthorized IP address", turn off the blocking of unknown addresses for SMTP keys in Brevo, under **Settings**, **Security**, **Authorized IPs**.

Render makes up `SECRET_KEY` itself. Reset links use the service's own web address. If you add your own domain, set `RESET_LINK_BASE_URL` to `https://<your domain>/reset-password`.

Every change merged into `main` goes live by itself, and signs everyone out. Run only one instance, because sign-ins and the limits on attempts are kept in memory.

## Schema Maintenance Notes

- Scripts for changes to the live database are in `database/changes`. The top of each file says whether it has been applied.
- Full SQL DDL lives in `schema.sql` (live structure as of 2026-12-24, plus the changes in `database/changes` since then, in the layout of `pg_dump --schema-only --schema=public --no-owner --no-privileges`).
- Every table records who created and last changed each record: `createddate`, `createdby`, `lastupdateddate` and `lastupdatedby`. Three older tables name one of the dates differently: `userapp.createdate`, `password_reset_tokens.created_at` and `party_directorychoice.updateddate`. The "by" columns hold a `userapp.userid`.
- `createddate` fills itself in. The backend must set the other three in every statement that adds or changes a record (see `app/models/audit.py`). Changes made directly in Supabase do not fill in who made them. Empty means not known, or never changed.
- Ids are numbered automatically in `party`, the service, rota, role, contact, address, relationship, profile and compliance tables. Leave the id out when you insert a record.
- 



