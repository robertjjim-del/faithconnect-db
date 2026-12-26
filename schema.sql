--
-- PostgreSQL database dump
--


-- Structure of the live FaithConnect `public` schema (PostgreSQL 17.6), read
-- from the system catalogs on 2026-12-24. Contains no table data.
-- Laid out like: pg_dump --schema-only --schema=public --no-owner --no-privileges

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: public; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA public;


--
-- Name: SCHEMA public; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA public IS 'standard public schema';


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: activitiesassignment; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.activitiesassignment (
    activitiesassignmentid integer NOT NULL,
    partyid integer NOT NULL,
    activitytypeid integer NOT NULL,
    serviceid integer NOT NULL,
    servicescheduleid integer NOT NULL,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid,
    enddate date,
    openunder18 boolean DEFAULT false NOT NULL,
    opentovolunteers boolean DEFAULT false NOT NULL
);


--
-- Name: TABLE activitiesassignment; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.activitiesassignment IS 'Planned activity slots linked to a party, service, and service schedule.';


--
-- Name: activitiesassignment_activitiesassignmentid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.activitiesassignment ALTER COLUMN activitiesassignmentid ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.activitiesassignment_activitiesassignmentid_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: activityassignment_guest; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.activityassignment_guest (
    activitiesassignmentid integer NOT NULL,
    guestid integer NOT NULL,
    assignmentdate date NOT NULL,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE activityassignment_guest; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.activityassignment_guest IS 'Guests who do an activity assignment on a given date.';


--
-- Name: activityassignment_individual; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.activityassignment_individual (
    activitiesassignmentid integer NOT NULL,
    partyid integer NOT NULL,
    assignmentdate date NOT NULL,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid,
    isaccepted boolean,
    answereddate timestamp with time zone,
    answeredby uuid,
    declinenote character varying(300),
    CONSTRAINT activityassignment_individual_answer_check CHECK (((isaccepted IS NULL) = (answereddate IS NULL))),
    CONSTRAINT activityassignment_individual_note_check CHECK (((declinenote IS NULL) OR (isaccepted IS FALSE)))
);


--
-- Name: TABLE activityassignment_individual; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.activityassignment_individual IS 'Individual assignments to specific activity assignment records on a given date.';


--
-- Name: activityassignment_offer; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.activityassignment_offer (
    activitiesassignmentid integer NOT NULL,
    partyid integer NOT NULL,
    assignmentdate date NOT NULL,
    offernote character varying(300),
    isapproved boolean,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE activityassignment_offer; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.activityassignment_offer IS 'Offers by members to do a job on a given date, and the answer of an admin.';


--
-- Name: address; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.address (
    addressid integer NOT NULL,
    pincode character varying NOT NULL,
    address1 character varying,
    address2 character varying,
    citynamecode character varying NOT NULL,
    statecode character varying NOT NULL,
    countrycode character varying NOT NULL,
    partyid integer NOT NULL,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE address; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.address IS 'Physical street addresses for parties, linked to city, state, country, and postal/pincode lookup values.';


--
-- Name: address_addressid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.address ALTER COLUMN addressid ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.address_addressid_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: city_lookup; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.city_lookup (
    citynamecode character varying NOT NULL,
    countrycode character varying NOT NULL,
    statecode character varying NOT NULL,
    cityname character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE city_lookup; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.city_lookup IS 'Reference lookup of cities mapped to state and country identifiers (e.g., London, Manchester, Edinburgh, Mumbai, Bengaluru).';


--
-- Name: country_lookup; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.country_lookup (
    countrycode character varying NOT NULL,
    countrydesc character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE country_lookup; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.country_lookup IS 'Reference lookup of countries (e.g., UK and IN).';


--
-- Name: guest; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.guest (
    guestid integer NOT NULL,
    tenantid uuid NOT NULL,
    guestname character varying(100) NOT NULL,
    comesfrom character varying(100),
    phone character varying(20),
    islisted boolean DEFAULT true NOT NULL,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE guest; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.guest IS 'People from outside the church who can be put on its rota. They have no login.';


--
-- Name: guest_guestid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.guest ALTER COLUMN guestid ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.guest_guestid_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: individual_compliance; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.individual_compliance (
    individualcomplianceid integer NOT NULL,
    partyroleassignment integer NOT NULL,
    partyid integer NOT NULL,
    roleid integer NOT NULL,
    checktypeid integer NOT NULL,
    checkleveld integer NOT NULL,
    issuedate date,
    expirydate date,
    statusid integer NOT NULL,
    issuingauthority character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE individual_compliance; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.individual_compliance IS 'Compliance and vetting records (such as DBS, safeguarding training, and right to work) tied to a party role assignment.';


--
-- Name: individual_compliance_individualcomplianceid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.individual_compliance ALTER COLUMN individualcomplianceid ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.individual_compliance_individualcomplianceid_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: party; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.party (
    partyid integer NOT NULL,
    partyname character varying,
    partytypeid integer NOT NULL,
    operation_status integer NOT NULL,
    tenantid uuid,
    isunder18 boolean,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE party; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.party IS 'Core entity table storing organizations, faith bodies, trusts, charities, and individuals.';


--
-- Name: party_changerequest; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.party_changerequest (
    partyid integer NOT NULL,
    isremoval boolean NOT NULL,
    details jsonb,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid,
    CONSTRAINT party_changerequest_details_check CHECK ((isremoval = (details IS NULL)))
);


--
-- Name: party_directorychoice; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.party_directorychoice (
    partyid integer NOT NULL,
    directoryname character varying,
    islisted boolean DEFAULT false NOT NULL,
    showmobile boolean DEFAULT false NOT NULL,
    showemail boolean DEFAULT false NOT NULL,
    showaddress boolean DEFAULT false NOT NULL,
    agreedby_partyid integer,
    agreeddate date,
    howagreed character varying,
    recordedby_userid uuid,
    updateddate timestamp with time zone DEFAULT now() NOT NULL,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdatedby uuid,
    needsconfirming boolean DEFAULT false NOT NULL,
    CONSTRAINT party_directorychoice_agreement_check CHECK (((NOT islisted) OR ((agreedby_partyid IS NOT NULL) AND (agreeddate IS NOT NULL))))
);


--
-- Name: party_merge; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.party_merge (
    mergeid integer NOT NULL,
    partyid integer NOT NULL,
    mergedpartyid integer NOT NULL,
    mergedname character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: party_merge_mergeid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.party_merge ALTER COLUMN mergeid ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.party_merge_mergeid_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: party_notduplicate; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.party_notduplicate (
    partyid integer NOT NULL,
    otherpartyid integer NOT NULL,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid,
    CONSTRAINT party_notduplicate_order_check CHECK ((partyid < otherpartyid))
);


--
-- Name: party_partyid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.party ALTER COLUMN partyid ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.party_partyid_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: party_religiousprofile; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.party_religiousprofile (
    party_religiousprofileid integer NOT NULL,
    partyid integer NOT NULL,
    denominationid integer,
    religionid integer NOT NULL,
    legalname character varying,
    yearfounded integer,
    vision character varying,
    mission character varying,
    statementoffaith character varying,
    charitycommissionnumber character varying,
    cicregistrationnumber character varying,
    trustregistrationnumber character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE party_religiousprofile; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.party_religiousprofile IS 'Extended faith, governance, mission, and registration details (such as charity, CIC, or trust numbers) for a party.';


--
-- Name: party_religiousprofile_party_religiousprofileid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.party_religiousprofile ALTER COLUMN party_religiousprofileid ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.party_religiousprofile_party_religiousprofileid_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: partycontacttype; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.partycontacttype (
    contacttypeid integer NOT NULL,
    contacttype character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE partycontacttype; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.partycontacttype IS 'Reference lookup of contact methods such as Email, Phone, Mobile, Website, Fax, Social Media, and Postal Address.';


--
-- Name: partymode_of_contact; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.partymode_of_contact (
    contactid integer NOT NULL,
    partyid integer NOT NULL,
    contacttypeid integer NOT NULL,
    contactvalue character varying,
    isprimary__y_n_ boolean,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE partymode_of_contact; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.partymode_of_contact IS 'Contact endpoints (email, phone, mobile, website, social media) for a party, including primary contact flags.';


--
-- Name: partymode_of_contact_contactid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.partymode_of_contact ALTER COLUMN contactid ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.partymode_of_contact_contactid_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: partyrelationship; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.partyrelationship (
    partyrelationshipid integer NOT NULL,
    relationshiptypeid integer NOT NULL,
    parent_party integer NOT NULL,
    child_party integer NOT NULL,
    validfromdate date,
    validtodate date,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid,
    relationname character varying(40),
    isparentsharing boolean,
    ischildsharing boolean
);


--
-- Name: TABLE partyrelationship; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.partyrelationship IS 'Hierarchical or affiliation relationships between parent and child parties over an effective date range.';


--
-- Name: partyrelationship_partyrelationshipid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.partyrelationship ALTER COLUMN partyrelationshipid ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.partyrelationship_partyrelationshipid_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: partyroleassignment; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.partyroleassignment (
    partyroleassignment integer NOT NULL,
    partyid integer NOT NULL,
    roleid integer NOT NULL,
    startdate date,
    enddate date,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE partyroleassignment; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.partyroleassignment IS 'Assignments of individuals (parties) to roles with start and end dates.';


--
-- Name: partyroleassignment_partyroleassignment_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.partyroleassignment ALTER COLUMN partyroleassignment ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.partyroleassignment_partyroleassignment_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: partyservice; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.partyservice (
    serviceid integer NOT NULL,
    partyid integer NOT NULL,
    servicetypeid integer NOT NULL,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE partyservice; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.partyservice IS 'Services or recurring programs offered by a party, linked to service types.';


--
-- Name: partyservice_serviceid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.partyservice ALTER COLUMN serviceid ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.partyservice_serviceid_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: partyserviceschedule; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.partyserviceschedule (
    servicescheduleid integer NOT NULL,
    serviceid integer NOT NULL,
    partyid integer NOT NULL,
    dayofweeklookupid integer NOT NULL,
    timeslotid integer NOT NULL,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid,
    startdate date,
    enddate date,
    servicename text,
    isspecial boolean DEFAULT false NOT NULL,
    CONSTRAINT partyserviceschedule_dates_check CHECK ((enddate >= startdate)),
    CONSTRAINT partyserviceschedule_special_check CHECK (((NOT isspecial) OR ((startdate IS NOT NULL) AND (enddate IS NOT NULL) AND (startdate = enddate))))
);


--
-- Name: TABLE partyserviceschedule; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.partyserviceschedule IS 'Schedule entries mapping a party service to days of the week and time slots.';


--
-- Name: partyserviceschedule_servicescheduleid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.partyserviceschedule ALTER COLUMN servicescheduleid ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.partyserviceschedule_servicescheduleid_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: password_reset_tokens; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.password_reset_tokens (
    token_id bigint NOT NULL,
    userid uuid NOT NULL,
    token_hash character varying(128) NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    used_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    requested_ip character varying(64),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: password_reset_tokens_token_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.password_reset_tokens_token_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: password_reset_tokens_token_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.password_reset_tokens_token_id_seq OWNED BY public.password_reset_tokens.token_id;


--
-- Name: pincode_lookup; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pincode_lookup (
    pincode character varying NOT NULL,
    statecode character varying NOT NULL,
    citynamecode character varying NOT NULL,
    countrycode character varying NOT NULL,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE pincode_lookup; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.pincode_lookup IS 'Reference lookup of postcodes and pincodes mapped to city, state, and country identifiers.';


--
-- Name: ref_activitytype; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ref_activitytype (
    activitytypeid integer NOT NULL,
    activitytype_name character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid,
    allowsguests boolean DEFAULT true NOT NULL
);


--
-- Name: TABLE ref_activitytype; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.ref_activitytype IS 'Reference lookup of event or rota activity types such as Speaker, Welcome / Rota Team, Tea Preparation, and Song Team.';


--
-- Name: ref_compliancechecktype; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ref_compliancechecktype (
    checktypeid integer NOT NULL,
    checktypename character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE ref_compliancechecktype; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.ref_compliancechecktype IS 'Reference lookup of compliance check categories such as DBS, Safeguarding Training, Right to Work, and Identity Verification.';


--
-- Name: ref_dayofweek; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ref_dayofweek (
    dayofweeklookupid integer NOT NULL,
    dayofweek character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE ref_dayofweek; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.ref_dayofweek IS 'Reference lookup for days of the week (Monday through Sunday).';


--
-- Name: ref_individual_compliancecheck; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ref_individual_compliancecheck (
    checkleveld integer NOT NULL,
    checklevel character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE ref_individual_compliancecheck; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.ref_individual_compliancecheck IS 'Reference lookup of vetting or check levels such as Basic, Standard, and Enhanced.';


--
-- Name: ref_partytype; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ref_partytype (
    partytypeid integer NOT NULL,
    partytypename character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE ref_partytype; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.ref_partytype IS 'Reference lookup for party classifications such as Church, Mosque, Temple, Charity, Trust, Diocese, and Individual.';


--
-- Name: ref_relationshiptype; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ref_relationshiptype (
    relationshiptypeid integer NOT NULL,
    relationshiptypename character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE ref_relationshiptype; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.ref_relationshiptype IS 'Reference lookup of relationship types between parties (e.g., Belongs to, Under Authority Of, Branch Of, Affiliated With).';


--
-- Name: ref_religion; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ref_religion (
    religionid integer NOT NULL,
    religionname character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE ref_religion; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.ref_religion IS 'Reference lookup of religions and non-religious classifications.';


--
-- Name: ref_role; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ref_role (
    roleid integer NOT NULL,
    rolename character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE ref_role; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.ref_role IS 'Reference lookup of organizational, ministry, and governance roles (e.g., Pastor, Priest, Bishop, Imam, Trustee, Treasurer).';


--
-- Name: ref_servicetype; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ref_servicetype (
    servicetypeid integer NOT NULL,
    service_name character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE ref_servicetype; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.ref_servicetype IS 'Reference lookup of service types such as Sunday Worship, Daily Prayer, Youth Service, Bible Study, and Festival Service.';


--
-- Name: ref_status; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ref_status (
    statusid integer NOT NULL,
    status_desc character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE ref_status; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.ref_status IS 'Reference lookup of lifecycle statuses such as Active, Inactive, Pending, Suspended, Closed, Archived, and Draft.';


--
-- Name: ref_timeslot; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ref_timeslot (
    timeslotid integer NOT NULL,
    starttime text DEFAULT '00:00'::text,
    endtime text DEFAULT '00:00'::text,
    timeslotlabel character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE ref_timeslot; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.ref_timeslot IS 'Reference lookup of recurring time slots with start time, end time, and period label.';


--
-- Name: religious_denomination; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.religious_denomination (
    denominationid integer NOT NULL,
    religionid integer NOT NULL,
    denominationname character varying,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE religious_denomination; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.religious_denomination IS 'Reference lookup of religious denominations linked to a religion identifier (e.g., Anglican, Methodist, Catholic, Sunni, Shia).';


--
-- Name: state_lookup; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.state_lookup (
    statecode character varying NOT NULL,
    statedesc character varying,
    countrycode character varying NOT NULL,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE state_lookup; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.state_lookup IS 'Reference lookup of states or regions mapped to country identifiers (e.g., England, Scotland, London, Maharashtra, Karnataka).';


--
-- Name: tenant; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tenant (
    tenantid uuid DEFAULT gen_random_uuid() NOT NULL,
    tenantname character varying(255) NOT NULL,
    createddate timestamp without time zone DEFAULT now(),
    slug text NOT NULL,
    logo_url text,
    statusid integer DEFAULT 1 NOT NULL,
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid,
    joincode text,
    joinopen boolean DEFAULT false NOT NULL,
    CONSTRAINT tenant_joinopen_check CHECK (((NOT joinopen) OR (joincode IS NOT NULL)))
);


--
-- Name: COLUMN tenant.slug; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.tenant.slug IS 'slug';


--
-- Name: COLUMN tenant.logo_url; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.tenant.logo_url IS 'logo_url';


--
-- Name: user_tenants; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.user_tenants (
    userid uuid NOT NULL,
    tenantid uuid NOT NULL,
    role_id integer,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: userapp; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.userapp (
    userid uuid DEFAULT gen_random_uuid() NOT NULL,
    createdate timestamp with time zone,
    lastlogindate timestamp with time zone,
    status text,
    username text NOT NULL,
    password text NOT NULL,
    firstname text,
    lastname text,
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE userapp; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.userapp IS 'System user accounts.';


--
-- Name: COLUMN userapp.password; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.userapp.password IS 'password';


--
-- Name: COLUMN userapp.firstname; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.userapp.firstname IS 'firstname';


--
-- Name: COLUMN userapp.lastname; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.userapp.lastname IS 'lastname';


--
-- Name: userapp_request; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.userapp_request (
    requestid integer NOT NULL,
    tenantid uuid NOT NULL,
    username text NOT NULL,
    firstname text NOT NULL,
    lastname text NOT NULL,
    mobile text,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid,
    password text,
    emailconfirmed boolean,
    CONSTRAINT userapp_request_signup_check CHECK (((password IS NULL) = (emailconfirmed IS NULL)))
);


--
-- Name: userapp_request_requestid_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.userapp_request ALTER COLUMN requestid ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.userapp_request_requestid_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: userpartymapping; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.userpartymapping (
    userid uuid NOT NULL,
    partyid integer NOT NULL,
    role_id integer NOT NULL,
    createddate timestamp with time zone DEFAULT now(),
    createdby uuid,
    lastupdateddate timestamp with time zone,
    lastupdatedby uuid
);


--
-- Name: TABLE userpartymapping; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.userpartymapping IS 'Mapping linking system users to parties, with a role from ref_role.';


--
-- Name: password_reset_tokens token_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.password_reset_tokens ALTER COLUMN token_id SET DEFAULT nextval('public.password_reset_tokens_token_id_seq'::regclass);


--
-- Name: activitiesassignment activitiesassignment_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.activitiesassignment
    ADD CONSTRAINT activitiesassignment_pkey PRIMARY KEY (activitiesassignmentid);


--
-- Name: activityassignment_guest activityassignment_guest_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.activityassignment_guest
    ADD CONSTRAINT activityassignment_guest_pkey PRIMARY KEY (activitiesassignmentid, guestid, assignmentdate);


--
-- Name: activityassignment_individual activityassignment_individual_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.activityassignment_individual
    ADD CONSTRAINT activityassignment_individual_pkey PRIMARY KEY (activitiesassignmentid, partyid, assignmentdate);


--
-- Name: activityassignment_offer activityassignment_offer_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.activityassignment_offer
    ADD CONSTRAINT activityassignment_offer_pkey PRIMARY KEY (activitiesassignmentid, partyid, assignmentdate);


--
-- Name: address address_addressid_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.address
    ADD CONSTRAINT address_addressid_key UNIQUE (addressid);


--
-- Name: address address_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.address
    ADD CONSTRAINT address_pkey PRIMARY KEY (addressid, pincode);


--
-- Name: city_lookup city_lookup_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.city_lookup
    ADD CONSTRAINT city_lookup_pkey PRIMARY KEY (citynamecode, countrycode, statecode);


--
-- Name: country_lookup country_lookup_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.country_lookup
    ADD CONSTRAINT country_lookup_pkey PRIMARY KEY (countrycode);


--
-- Name: guest guest_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.guest
    ADD CONSTRAINT guest_pkey PRIMARY KEY (guestid);


--
-- Name: individual_compliance individual_compliance_individualcomplianceid_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.individual_compliance
    ADD CONSTRAINT individual_compliance_individualcomplianceid_key UNIQUE (individualcomplianceid);


--
-- Name: individual_compliance individual_compliance_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.individual_compliance
    ADD CONSTRAINT individual_compliance_pkey PRIMARY KEY (individualcomplianceid, partyroleassignment, partyid, roleid);


--
-- Name: party_changerequest party_changerequest_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party_changerequest
    ADD CONSTRAINT party_changerequest_pkey PRIMARY KEY (partyid);


--
-- Name: party_directorychoice party_directorychoice_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party_directorychoice
    ADD CONSTRAINT party_directorychoice_pkey PRIMARY KEY (partyid);


--
-- Name: party_merge party_merge_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party_merge
    ADD CONSTRAINT party_merge_pkey PRIMARY KEY (mergeid);


--
-- Name: party_notduplicate party_notduplicate_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party_notduplicate
    ADD CONSTRAINT party_notduplicate_pkey PRIMARY KEY (partyid, otherpartyid);


--
-- Name: party party_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party
    ADD CONSTRAINT party_pkey PRIMARY KEY (partyid);


--
-- Name: party_religiousprofile party_religiousprofile_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party_religiousprofile
    ADD CONSTRAINT party_religiousprofile_pkey PRIMARY KEY (party_religiousprofileid);


--
-- Name: partycontacttype partycontacttype_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partycontacttype
    ADD CONSTRAINT partycontacttype_pkey PRIMARY KEY (contacttypeid);


--
-- Name: partymode_of_contact partymode_of_contact_contactid_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partymode_of_contact
    ADD CONSTRAINT partymode_of_contact_contactid_key UNIQUE (contactid);


--
-- Name: partymode_of_contact partymode_of_contact_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partymode_of_contact
    ADD CONSTRAINT partymode_of_contact_pkey PRIMARY KEY (contactid, partyid);


--
-- Name: partyrelationship partyrelationship_partyrelationshipid_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyrelationship
    ADD CONSTRAINT partyrelationship_partyrelationshipid_key UNIQUE (partyrelationshipid);


--
-- Name: partyrelationship partyrelationship_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyrelationship
    ADD CONSTRAINT partyrelationship_pkey PRIMARY KEY (partyrelationshipid, relationshiptypeid);


--
-- Name: partyroleassignment partyroleassignment_partyroleassignment_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyroleassignment
    ADD CONSTRAINT partyroleassignment_partyroleassignment_key UNIQUE (partyroleassignment);


--
-- Name: partyroleassignment partyroleassignment_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyroleassignment
    ADD CONSTRAINT partyroleassignment_pkey PRIMARY KEY (partyroleassignment, partyid, roleid);


--
-- Name: partyservice partyservice_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyservice
    ADD CONSTRAINT partyservice_pkey PRIMARY KEY (serviceid, partyid);


--
-- Name: partyservice partyservice_serviceid_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyservice
    ADD CONSTRAINT partyservice_serviceid_key UNIQUE (serviceid);


--
-- Name: partyserviceschedule partyserviceschedule_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyserviceschedule
    ADD CONSTRAINT partyserviceschedule_pkey PRIMARY KEY (servicescheduleid, serviceid, partyid);


--
-- Name: partyserviceschedule partyserviceschedule_servicescheduleid_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyserviceschedule
    ADD CONSTRAINT partyserviceschedule_servicescheduleid_key UNIQUE (servicescheduleid);


--
-- Name: password_reset_tokens password_reset_tokens_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.password_reset_tokens
    ADD CONSTRAINT password_reset_tokens_pkey PRIMARY KEY (token_id);


--
-- Name: password_reset_tokens password_reset_tokens_token_hash_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.password_reset_tokens
    ADD CONSTRAINT password_reset_tokens_token_hash_key UNIQUE (token_hash);


--
-- Name: pincode_lookup pincode_lookup_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pincode_lookup
    ADD CONSTRAINT pincode_lookup_pkey PRIMARY KEY (pincode, statecode, citynamecode, countrycode);


--
-- Name: ref_activitytype ref_activitytype_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ref_activitytype
    ADD CONSTRAINT ref_activitytype_pkey PRIMARY KEY (activitytypeid);


--
-- Name: ref_compliancechecktype ref_compliancechecktype_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ref_compliancechecktype
    ADD CONSTRAINT ref_compliancechecktype_pkey PRIMARY KEY (checktypeid);


--
-- Name: ref_dayofweek ref_dayofweek_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ref_dayofweek
    ADD CONSTRAINT ref_dayofweek_pkey PRIMARY KEY (dayofweeklookupid);


--
-- Name: ref_individual_compliancecheck ref_individual_compliancecheck_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ref_individual_compliancecheck
    ADD CONSTRAINT ref_individual_compliancecheck_pkey PRIMARY KEY (checkleveld);


--
-- Name: ref_partytype ref_partytype_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ref_partytype
    ADD CONSTRAINT ref_partytype_pkey PRIMARY KEY (partytypeid);


--
-- Name: ref_relationshiptype ref_relationshiptype_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ref_relationshiptype
    ADD CONSTRAINT ref_relationshiptype_pkey PRIMARY KEY (relationshiptypeid);


--
-- Name: ref_religion ref_religion_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ref_religion
    ADD CONSTRAINT ref_religion_pkey PRIMARY KEY (religionid);


--
-- Name: ref_role ref_role_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ref_role
    ADD CONSTRAINT ref_role_pkey PRIMARY KEY (roleid);


--
-- Name: ref_servicetype ref_servicetype_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ref_servicetype
    ADD CONSTRAINT ref_servicetype_pkey PRIMARY KEY (servicetypeid);


--
-- Name: ref_status ref_status_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ref_status
    ADD CONSTRAINT ref_status_pkey PRIMARY KEY (statusid);


--
-- Name: ref_timeslot ref_timeslot_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ref_timeslot
    ADD CONSTRAINT ref_timeslot_pkey PRIMARY KEY (timeslotid);


--
-- Name: religious_denomination religious_denomination_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.religious_denomination
    ADD CONSTRAINT religious_denomination_pkey PRIMARY KEY (denominationid, religionid);


--
-- Name: state_lookup state_lookup_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.state_lookup
    ADD CONSTRAINT state_lookup_pkey PRIMARY KEY (statecode, countrycode);


--
-- Name: tenant tenant_joincode_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tenant
    ADD CONSTRAINT tenant_joincode_key UNIQUE (joincode);


--
-- Name: tenant tenant_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tenant
    ADD CONSTRAINT tenant_pkey PRIMARY KEY (tenantid);


--
-- Name: user_tenants user_tenants_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_tenants
    ADD CONSTRAINT user_tenants_pkey PRIMARY KEY (userid, tenantid);


--
-- Name: userapp userapp_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.userapp
    ADD CONSTRAINT userapp_pkey PRIMARY KEY (userid);


--
-- Name: userapp_request userapp_request_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.userapp_request
    ADD CONSTRAINT userapp_request_pkey PRIMARY KEY (requestid);


--
-- Name: userapp_request userapp_request_tenantid_username_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.userapp_request
    ADD CONSTRAINT userapp_request_tenantid_username_key UNIQUE (tenantid, username);


--
-- Name: userapp userapp_username_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.userapp
    ADD CONSTRAINT userapp_username_key UNIQUE (username);


--
-- Name: userpartymapping userpartymapping_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.userpartymapping
    ADD CONSTRAINT userpartymapping_pkey PRIMARY KEY (userid, partyid);


--
-- Name: ix_reset_tokens_expires_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_reset_tokens_expires_at ON public.password_reset_tokens USING btree (expires_at);


--
-- Name: ix_reset_tokens_userid; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_reset_tokens_userid ON public.password_reset_tokens USING btree (userid);


--
-- Name: tenant_slug_lower_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX tenant_slug_lower_key ON public.tenant USING btree (lower(slug));


--
-- Name: activitiesassignment activitiesassignment_activitytypeid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.activitiesassignment
    ADD CONSTRAINT activitiesassignment_activitytypeid_fkey FOREIGN KEY (activitytypeid) REFERENCES public.ref_activitytype(activitytypeid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: activitiesassignment activitiesassignment_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.activitiesassignment
    ADD CONSTRAINT activitiesassignment_partyid_fkey FOREIGN KEY (partyid) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: activitiesassignment activitiesassignment_servicescheduleid_serviceid_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.activitiesassignment
    ADD CONSTRAINT activitiesassignment_servicescheduleid_serviceid_partyid_fkey FOREIGN KEY (servicescheduleid, serviceid, partyid) REFERENCES public.partyserviceschedule(servicescheduleid, serviceid, partyid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: activityassignment_guest activityassignment_guest_activitiesassignmentid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.activityassignment_guest
    ADD CONSTRAINT activityassignment_guest_activitiesassignmentid_fkey FOREIGN KEY (activitiesassignmentid) REFERENCES public.activitiesassignment(activitiesassignmentid) ON UPDATE RESTRICT ON DELETE CASCADE;


--
-- Name: activityassignment_guest activityassignment_guest_guestid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.activityassignment_guest
    ADD CONSTRAINT activityassignment_guest_guestid_fkey FOREIGN KEY (guestid) REFERENCES public.guest(guestid) ON UPDATE RESTRICT ON DELETE CASCADE;


--
-- Name: activityassignment_individual activityassignment_individual_activitiesassignmentid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.activityassignment_individual
    ADD CONSTRAINT activityassignment_individual_activitiesassignmentid_fkey FOREIGN KEY (activitiesassignmentid) REFERENCES public.activitiesassignment(activitiesassignmentid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: activityassignment_individual activityassignment_individual_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.activityassignment_individual
    ADD CONSTRAINT activityassignment_individual_partyid_fkey FOREIGN KEY (partyid) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: activityassignment_offer activityassignment_offer_activitiesassignmentid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.activityassignment_offer
    ADD CONSTRAINT activityassignment_offer_activitiesassignmentid_fkey FOREIGN KEY (activitiesassignmentid) REFERENCES public.activitiesassignment(activitiesassignmentid) ON UPDATE RESTRICT ON DELETE CASCADE;


--
-- Name: activityassignment_offer activityassignment_offer_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.activityassignment_offer
    ADD CONSTRAINT activityassignment_offer_partyid_fkey FOREIGN KEY (partyid) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE CASCADE;


--
-- Name: address address_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.address
    ADD CONSTRAINT address_partyid_fkey FOREIGN KEY (partyid) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: address address_pincode_statecode_citynamecode_countrycode_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.address
    ADD CONSTRAINT address_pincode_statecode_citynamecode_countrycode_fkey FOREIGN KEY (pincode, statecode, citynamecode, countrycode) REFERENCES public.pincode_lookup(pincode, statecode, citynamecode, countrycode) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: city_lookup city_lookup_countrycode_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.city_lookup
    ADD CONSTRAINT city_lookup_countrycode_fkey FOREIGN KEY (countrycode) REFERENCES public.country_lookup(countrycode) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: city_lookup city_lookup_statecode_countrycode_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.city_lookup
    ADD CONSTRAINT city_lookup_statecode_countrycode_fkey FOREIGN KEY (statecode, countrycode) REFERENCES public.state_lookup(statecode, countrycode) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: guest guest_tenantid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.guest
    ADD CONSTRAINT guest_tenantid_fkey FOREIGN KEY (tenantid) REFERENCES public.tenant(tenantid) ON UPDATE RESTRICT ON DELETE CASCADE;


--
-- Name: individual_compliance individual_compliance_checkleveld_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.individual_compliance
    ADD CONSTRAINT individual_compliance_checkleveld_fkey FOREIGN KEY (checkleveld) REFERENCES public.ref_individual_compliancecheck(checkleveld) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: individual_compliance individual_compliance_checktypeid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.individual_compliance
    ADD CONSTRAINT individual_compliance_checktypeid_fkey FOREIGN KEY (checktypeid) REFERENCES public.ref_compliancechecktype(checktypeid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: individual_compliance individual_compliance_partyroleassignment_partyid_roleid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.individual_compliance
    ADD CONSTRAINT individual_compliance_partyroleassignment_partyid_roleid_fkey FOREIGN KEY (partyroleassignment, partyid, roleid) REFERENCES public.partyroleassignment(partyroleassignment, partyid, roleid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: individual_compliance individual_compliance_statusid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.individual_compliance
    ADD CONSTRAINT individual_compliance_statusid_fkey FOREIGN KEY (statusid) REFERENCES public.ref_status(statusid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: party_changerequest party_changerequest_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party_changerequest
    ADD CONSTRAINT party_changerequest_partyid_fkey FOREIGN KEY (partyid) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE CASCADE;


--
-- Name: party_directorychoice party_directorychoice_agreedby_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party_directorychoice
    ADD CONSTRAINT party_directorychoice_agreedby_partyid_fkey FOREIGN KEY (agreedby_partyid) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: party_directorychoice party_directorychoice_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party_directorychoice
    ADD CONSTRAINT party_directorychoice_partyid_fkey FOREIGN KEY (partyid) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE CASCADE;


--
-- Name: party_directorychoice party_directorychoice_recordedby_userid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party_directorychoice
    ADD CONSTRAINT party_directorychoice_recordedby_userid_fkey FOREIGN KEY (recordedby_userid) REFERENCES public.userapp(userid) ON UPDATE RESTRICT ON DELETE SET NULL;


--
-- Name: party_merge party_merge_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party_merge
    ADD CONSTRAINT party_merge_partyid_fkey FOREIGN KEY (partyid) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE CASCADE;


--
-- Name: party_notduplicate party_notduplicate_otherpartyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party_notduplicate
    ADD CONSTRAINT party_notduplicate_otherpartyid_fkey FOREIGN KEY (otherpartyid) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE CASCADE;


--
-- Name: party_notduplicate party_notduplicate_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party_notduplicate
    ADD CONSTRAINT party_notduplicate_partyid_fkey FOREIGN KEY (partyid) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE CASCADE;


--
-- Name: party party_operation_status_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party
    ADD CONSTRAINT party_operation_status_fkey FOREIGN KEY (operation_status) REFERENCES public.ref_status(statusid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: party party_partytypeid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party
    ADD CONSTRAINT party_partytypeid_fkey FOREIGN KEY (partytypeid) REFERENCES public.ref_partytype(partytypeid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: party_religiousprofile party_religiousprofile_denominationid_religionid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party_religiousprofile
    ADD CONSTRAINT party_religiousprofile_denominationid_religionid_fkey FOREIGN KEY (denominationid, religionid) REFERENCES public.religious_denomination(denominationid, religionid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: party_religiousprofile party_religiousprofile_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party_religiousprofile
    ADD CONSTRAINT party_religiousprofile_partyid_fkey FOREIGN KEY (partyid) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: party_religiousprofile party_religiousprofile_religionid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party_religiousprofile
    ADD CONSTRAINT party_religiousprofile_religionid_fkey FOREIGN KEY (religionid) REFERENCES public.ref_religion(religionid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: party party_tenantid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.party
    ADD CONSTRAINT party_tenantid_fkey FOREIGN KEY (tenantid) REFERENCES public.tenant(tenantid);


--
-- Name: partymode_of_contact partymode_of_contact_contacttypeid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partymode_of_contact
    ADD CONSTRAINT partymode_of_contact_contacttypeid_fkey FOREIGN KEY (contacttypeid) REFERENCES public.partycontacttype(contacttypeid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: partymode_of_contact partymode_of_contact_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partymode_of_contact
    ADD CONSTRAINT partymode_of_contact_partyid_fkey FOREIGN KEY (partyid) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: partyrelationship partyrelationship_child_party_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyrelationship
    ADD CONSTRAINT partyrelationship_child_party_fkey FOREIGN KEY (child_party) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: partyrelationship partyrelationship_parent_party_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyrelationship
    ADD CONSTRAINT partyrelationship_parent_party_fkey FOREIGN KEY (parent_party) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: partyrelationship partyrelationship_relationshiptypeid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyrelationship
    ADD CONSTRAINT partyrelationship_relationshiptypeid_fkey FOREIGN KEY (relationshiptypeid) REFERENCES public.ref_relationshiptype(relationshiptypeid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: partyroleassignment partyroleassignment_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyroleassignment
    ADD CONSTRAINT partyroleassignment_partyid_fkey FOREIGN KEY (partyid) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: partyroleassignment partyroleassignment_roleid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyroleassignment
    ADD CONSTRAINT partyroleassignment_roleid_fkey FOREIGN KEY (roleid) REFERENCES public.ref_role(roleid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: partyservice partyservice_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyservice
    ADD CONSTRAINT partyservice_partyid_fkey FOREIGN KEY (partyid) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: partyservice partyservice_servicetypeid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyservice
    ADD CONSTRAINT partyservice_servicetypeid_fkey FOREIGN KEY (servicetypeid) REFERENCES public.ref_servicetype(servicetypeid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: partyserviceschedule partyserviceschedule_dayofweeklookupid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyserviceschedule
    ADD CONSTRAINT partyserviceschedule_dayofweeklookupid_fkey FOREIGN KEY (dayofweeklookupid) REFERENCES public.ref_dayofweek(dayofweeklookupid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: partyserviceschedule partyserviceschedule_serviceid_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyserviceschedule
    ADD CONSTRAINT partyserviceschedule_serviceid_partyid_fkey FOREIGN KEY (serviceid, partyid) REFERENCES public.partyservice(serviceid, partyid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: partyserviceschedule partyserviceschedule_timeslotid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partyserviceschedule
    ADD CONSTRAINT partyserviceschedule_timeslotid_fkey FOREIGN KEY (timeslotid) REFERENCES public.ref_timeslot(timeslotid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: password_reset_tokens password_reset_tokens_userid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.password_reset_tokens
    ADD CONSTRAINT password_reset_tokens_userid_fkey FOREIGN KEY (userid) REFERENCES public.userapp(userid) ON DELETE CASCADE;


--
-- Name: pincode_lookup pincode_lookup_citynamecode_countrycode_statecode_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pincode_lookup
    ADD CONSTRAINT pincode_lookup_citynamecode_countrycode_statecode_fkey FOREIGN KEY (citynamecode, countrycode, statecode) REFERENCES public.city_lookup(citynamecode, countrycode, statecode) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: religious_denomination religious_denomination_religionid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.religious_denomination
    ADD CONSTRAINT religious_denomination_religionid_fkey FOREIGN KEY (religionid) REFERENCES public.ref_religion(religionid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: tenant tenant_statusid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tenant
    ADD CONSTRAINT tenant_statusid_fkey FOREIGN KEY (statusid) REFERENCES public.ref_status(statusid);


--
-- Name: user_tenants user_tenants_role_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_tenants
    ADD CONSTRAINT user_tenants_role_id_fkey FOREIGN KEY (role_id) REFERENCES public.ref_role(roleid);


--
-- Name: user_tenants user_tenants_tenantid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_tenants
    ADD CONSTRAINT user_tenants_tenantid_fkey FOREIGN KEY (tenantid) REFERENCES public.tenant(tenantid) ON DELETE CASCADE;


--
-- Name: user_tenants user_tenants_userid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_tenants
    ADD CONSTRAINT user_tenants_userid_fkey FOREIGN KEY (userid) REFERENCES public.userapp(userid) ON DELETE CASCADE;


--
-- Name: userapp_request userapp_request_tenantid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.userapp_request
    ADD CONSTRAINT userapp_request_tenantid_fkey FOREIGN KEY (tenantid) REFERENCES public.tenant(tenantid) ON UPDATE RESTRICT ON DELETE CASCADE;


--
-- Name: userpartymapping userpartymapping_partyid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.userpartymapping
    ADD CONSTRAINT userpartymapping_partyid_fkey FOREIGN KEY (partyid) REFERENCES public.party(partyid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: userpartymapping userpartymapping_role_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.userpartymapping
    ADD CONSTRAINT userpartymapping_role_id_fkey FOREIGN KEY (role_id) REFERENCES public.ref_role(roleid) ON UPDATE RESTRICT ON DELETE RESTRICT;


--
-- Name: userpartymapping userpartymapping_userid_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.userpartymapping
    ADD CONSTRAINT userpartymapping_userid_fkey FOREIGN KEY (userid) REFERENCES public.userapp(userid);


--
-- Name: activitiesassignment; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.activitiesassignment ENABLE ROW LEVEL SECURITY;

--
-- Name: activityassignment_guest; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.activityassignment_guest ENABLE ROW LEVEL SECURITY;

--
-- Name: activityassignment_individual; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.activityassignment_individual ENABLE ROW LEVEL SECURITY;

--
-- Name: activityassignment_offer; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.activityassignment_offer ENABLE ROW LEVEL SECURITY;

--
-- Name: address; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.address ENABLE ROW LEVEL SECURITY;

--
-- Name: city_lookup; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.city_lookup ENABLE ROW LEVEL SECURITY;

--
-- Name: country_lookup; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.country_lookup ENABLE ROW LEVEL SECURITY;

--
-- Name: guest; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.guest ENABLE ROW LEVEL SECURITY;

--
-- Name: individual_compliance; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.individual_compliance ENABLE ROW LEVEL SECURITY;

--
-- Name: party; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.party ENABLE ROW LEVEL SECURITY;

--
-- Name: party_changerequest; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.party_changerequest ENABLE ROW LEVEL SECURITY;

--
-- Name: party_directorychoice; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.party_directorychoice ENABLE ROW LEVEL SECURITY;

--
-- Name: party_merge; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.party_merge ENABLE ROW LEVEL SECURITY;

--
-- Name: party_notduplicate; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.party_notduplicate ENABLE ROW LEVEL SECURITY;

--
-- Name: party_religiousprofile; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.party_religiousprofile ENABLE ROW LEVEL SECURITY;

--
-- Name: partycontacttype; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.partycontacttype ENABLE ROW LEVEL SECURITY;

--
-- Name: partymode_of_contact; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.partymode_of_contact ENABLE ROW LEVEL SECURITY;

--
-- Name: partyrelationship; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.partyrelationship ENABLE ROW LEVEL SECURITY;

--
-- Name: partyroleassignment; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.partyroleassignment ENABLE ROW LEVEL SECURITY;

--
-- Name: partyservice; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.partyservice ENABLE ROW LEVEL SECURITY;

--
-- Name: partyserviceschedule; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.partyserviceschedule ENABLE ROW LEVEL SECURITY;

--
-- Name: password_reset_tokens; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.password_reset_tokens ENABLE ROW LEVEL SECURITY;

--
-- Name: pincode_lookup; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.pincode_lookup ENABLE ROW LEVEL SECURITY;

--
-- Name: ref_activitytype; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ref_activitytype ENABLE ROW LEVEL SECURITY;

--
-- Name: ref_compliancechecktype; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ref_compliancechecktype ENABLE ROW LEVEL SECURITY;

--
-- Name: ref_dayofweek; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ref_dayofweek ENABLE ROW LEVEL SECURITY;

--
-- Name: ref_individual_compliancecheck; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ref_individual_compliancecheck ENABLE ROW LEVEL SECURITY;

--
-- Name: ref_partytype; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ref_partytype ENABLE ROW LEVEL SECURITY;

--
-- Name: ref_relationshiptype; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ref_relationshiptype ENABLE ROW LEVEL SECURITY;

--
-- Name: ref_religion; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ref_religion ENABLE ROW LEVEL SECURITY;

--
-- Name: ref_role; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ref_role ENABLE ROW LEVEL SECURITY;

--
-- Name: ref_servicetype; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ref_servicetype ENABLE ROW LEVEL SECURITY;

--
-- Name: ref_status; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ref_status ENABLE ROW LEVEL SECURITY;

--
-- Name: ref_timeslot; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ref_timeslot ENABLE ROW LEVEL SECURITY;

--
-- Name: religious_denomination; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.religious_denomination ENABLE ROW LEVEL SECURITY;

--
-- Name: state_lookup; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.state_lookup ENABLE ROW LEVEL SECURITY;

--
-- Name: tenant; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.tenant ENABLE ROW LEVEL SECURITY;

--
-- Name: user_tenants; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.user_tenants ENABLE ROW LEVEL SECURITY;

--
-- Name: userapp; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.userapp ENABLE ROW LEVEL SECURITY;

--
-- Name: userapp_request; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.userapp_request ENABLE ROW LEVEL SECURITY;

--
-- Name: userpartymapping; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.userpartymapping ENABLE ROW LEVEL SECURITY;

--
-- PostgreSQL database dump complete
--

