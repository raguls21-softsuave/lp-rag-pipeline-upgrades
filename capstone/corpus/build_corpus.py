"""
Builds the capstone corpus: the Track F brief's contract library, generated
deterministically because we do not have the client's 60 executed MSAs.

What it writes to data_capstone/:
  KESTREL_MSA_Template.pdf          the base MSA template (no counterparty)
  Schedule_1_Defined_Terms.pdf      the defined-terms schedule ("Affiliate" is NOT its ordinary meaning)
  Fallback_Clause_Playbook.pdf      legal's negotiating fallbacks -- PRIVILEGED, never leaves to a client
  Governing_Law_and_Venue_Table.pdf one row per counterparty
  Cnnn_<Name>_MSA.pdf               60 executed MSAs (20 of them scanned, image-only)
  Cnnn_<Name>_SOW1.pdf              one SOW per account (3 conflict with the MSA on liability)
  Cnnn_<Name>_Amendment1.pdf        18 accounts (termination notice / payment terms / Affiliate)
  Cnnn_<Name>_Amendment2.pdf        12 accounts -- the two Amendment No.2 forms that replace clause 11.3
  manifest.json                     document metadata (what a DMS would hold: type, account, date, scanned)

And to capstone/corpus/:
  ground_truth.json   the operative answer per account -- read by the EVAL ONLY, never by the system
  source_text/        the exact text behind every scanned PDF, to measure OCR error against

All names are fictional. Rebuild with:  python -m capstone.corpus.build_corpus
"""

from __future__ import annotations
import json
import zlib
import random
import shutil
from datetime import date, timedelta
from pathlib import Path

from capstone.corpus.pdfwriter import write_text_pdf
from capstone.corpus.scan import write_scanned_pdf

RAG_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = RAG_ROOT / "data_capstone"
HERE = Path(__file__).resolve().parent
SEED = 1112

SUPPLIER = "Kestrel Systems Ltd"

_FIRST = ["Aldermoor", "Brackenfold", "Corrivale", "Dunhallow", "Elderwick", "Fenmarsh", "Glaswick",
          "Harrowdene", "Ivelstone", "Juniperhay", "Kilnsey", "Larchmere", "Marrowby", "Nethercote",
          "Oakenshaw", "Pellbridge", "Quillfern", "Rookhaven", "Saltmarsh", "Thistlecombe"]
_SECOND = ["Freight", "Analytics", "Biologics", "Retail Group", "Energy", "Mutual", "Robotics", "Foods",
           "Telecom", "Aerostructures"]
_SUFFIX = {"England and Wales": "Ltd", "New York": "Inc.", "Delaware": "LLC", "Germany": "GmbH",
           "Singapore": "Pte. Ltd.", "Ontario": "Corp."}

LAWS = [
    ("England and Wales", "the courts of England and Wales, sitting in London, have exclusive jurisdiction"),
    ("New York", "the state and federal courts located in New York County, New York have exclusive jurisdiction"),
    ("Delaware", "the Court of Chancery of the State of Delaware has exclusive jurisdiction"),
    ("Germany", "the courts of Frankfurt am Main have exclusive jurisdiction"),
    ("Singapore", "disputes are finally resolved by arbitration administered by the SIAC, seated in Singapore"),
    ("Ontario", "the courts of the Province of Ontario, sitting in Toronto, have exclusive jurisdiction"),
]

_PEOPLE = ["Amara Okafor", "Bastian Kruger", "Chloe Ferreira", "Dmitri Volkov", "Elena Rossi", "Farid Haddad",
           "Grace Nakamura", "Hugo Lindqvist", "Isla McKenzie", "Jonas Weber", "Keira Douglas", "Liam O'Neill",
           "Maya Iyer", "Nikolai Petrov", "Olivia Brandt", "Priya Raman", "Quentin Moreau", "Rosa Delgado",
           "Samuel Achebe", "Tara Whitfield"]

N_ACCOUNTS = 60

WORDS = {12: "twelve (12)", 18: "eighteen (18)", 24: "twenty-four (24)", 30: "thirty (30)", 45: "forty-five (45)",
         60: "sixty (60)", 90: "ninety (90)"}


def fmt_date(d):
    return f"{d.day} {d.strftime('%B')} {d.year}"


# --------------------------------------------------------------------------------------------
# Document text
# --------------------------------------------------------------------------------------------

def msa_text(acct):
    law, venue = acct["law"], acct["venue"]
    notice = WORDS[acct["msa_termination_days"]]
    signer_c, signer_s = acct["signatory"], acct["supplier_signatory"]
    return f"""MASTER SERVICES AGREEMENT
Agreement No. {acct['msa_id']}

This Master Services Agreement is made between {SUPPLIER} (the "Supplier") and {acct['name']} (the "Customer").
Effective Date: {fmt_date(acct['msa_date'])}

Clause 1 Definitions and Interpretation
1.1 Defined terms
Capitalised terms used in this Agreement have the meanings given in Schedule 1 (Defined Terms) of the Kestrel MSA terms. Where a capitalised term is used, the Schedule 1 definition applies and not the ordinary meaning of the word.
1.2 Interpretation
Headings do not affect interpretation. References to clauses are to clauses of this Agreement. The words including and include mean including without limitation.

Clause 2 Structure and Precedence
2.1 Statements of Work
The Services are ordered under one or more Statements of Work, each of which incorporates the terms of this Agreement.
2.2 Order of precedence
In the event of conflict between this Agreement and a Statement of Work, this Agreement prevails, unless the Statement of Work expressly states that it overrides a specific numbered clause of this Agreement, in which case the Statement of Work prevails for the Services under that Statement of Work only.
2.3 Amendments
This Agreement may be amended only by a written amendment signed by both parties. A later amendment prevails over an earlier amendment and over this Agreement to the extent of any conflict, from the amendment's effective date.

Clause 3 Services
3.1 Provision of Services
The Supplier shall provide the Services described in each Statement of Work with reasonable skill and care.
3.2 Service levels
The Supplier shall meet the service levels set out in the applicable Statement of Work. Service credits are the Customer's sole financial remedy for a service level failure.

Clause 4 Customer Obligations
4.1 Cooperation
The Customer shall provide timely access to information, premises and personnel reasonably required by the Supplier.

Clause 5 Fees and Payment
5.1 Fees
The Customer shall pay the Fees set out in each Statement of Work.
5.2 Payment terms
Invoices are payable within thirty (30) days of the date of receipt of a valid invoice.
5.3 Late payment
Overdue amounts bear interest at two per cent (2%) per annum above the base rate of the Bank of England.

Clause 6 Intellectual Property
6.1 Supplier materials
The Supplier retains all Intellectual Property Rights in its pre-existing materials.
6.2 Deliverables
On payment in full, Intellectual Property Rights in the Deliverables vest in the Customer.

Clause 7 Confidentiality
7.1 Obligations
Each party shall keep the other party's Confidential Information confidential and use it only to perform this Agreement.
7.2 Duration
The obligations in this clause 7 survive termination for five (5) years.

Clause 8 Data Protection
8.1 Processing
Each party shall comply with applicable data protection law. The Supplier processes Customer personal data only on the Customer's documented instructions.

Clause 9 Warranties
9.1 Mutual warranties
Each party warrants that it has full capacity and authority to enter into this Agreement.

Clause 10 Insurance
10.1 Cover
The Supplier shall maintain professional indemnity insurance of not less than USD 5,000,000 per claim.

Clause 11 Limitation of Liability
11.1 Unlimited liability
Nothing in this Agreement limits either party's liability for death or personal injury caused by negligence, for fraud, for breach of clause 7 (Confidentiality), or under the indemnity in clause 12.1.
11.2 Exclusion of indirect loss
Neither party is liable for any indirect or consequential loss, or for loss of profit, revenue or goodwill.
11.3 Cap on liability
Subject to clauses 11.1 and 11.2, each party's total aggregate liability arising out of or in connection with this Agreement shall not exceed an amount equal to the Fees paid or payable in the twelve (12) months preceding the event giving rise to the claim.

Clause 12 Indemnities
12.1 Intellectual property indemnity
The Supplier shall indemnify the Customer and its Affiliates against all Losses arising from any third-party claim that the Deliverables infringe that third party's Intellectual Property Rights.
12.2 Customer data indemnity
The Customer shall indemnify the Supplier against all Losses arising from any third-party claim that the Customer's data, as supplied to the Supplier, infringes that third party's rights.
12.3 Indemnity procedure
The indemnified party shall notify the indemnifying party of a claim in writing within thirty (30) days of becoming aware of it, allow the indemnifying party conduct of the claim, and make no admission without the indemnifying party's consent. A failure to notify within that period reduces the indemnity to the extent the indemnifying party is prejudiced.

Clause 13 Term and Termination
13.1 Term
This Agreement starts on the Effective Date and continues for an initial term of three (3) years, then renews for successive periods of twelve (12) months unless terminated under this clause 13.
13.2 Termination for convenience
Either party may terminate this Agreement for convenience by giving not less than {notice} days' written notice to the other party.
13.3 Termination for cause
Either party may terminate this Agreement immediately by written notice if the other party commits a material breach that is not remedied within thirty (30) days of written notice requiring it to be remedied, or becomes insolvent.
13.4 Consequences of termination
On termination the Customer shall pay all Fees for Services performed up to the termination date. Clauses 6, 7, 11 and 12 survive termination.

Clause 14 Governing Law and Jurisdiction
14.1 Governing law
This Agreement and any dispute arising out of it are governed by the laws of {law}.
14.2 Jurisdiction
In relation to any dispute arising out of this Agreement, {venue}.

Clause 15 General
15.1 Notices
Notices must be in writing and sent to the addresses below. Customer notices: {signer_c}, {acct['email']}, telephone {acct['phone']}.
15.2 Entire agreement
This Agreement, together with its Statements of Work and any signed amendments, is the entire agreement between the parties.

SIGNED for {SUPPLIER} by {signer_s}, Director.
SIGNED for {acct['name']} by {signer_c}, General Counsel.
"""


def template_text():
    acct = {"msa_id": "TEMPLATE", "name": "[CUSTOMER NAME]", "msa_date": date(2021, 1, 1), "law": "[GOVERNING LAW]",
            "venue": "[VENUE]", "msa_termination_days": 90, "signatory": "[NAME]", "supplier_signatory": "[NAME]",
            "email": "[EMAIL]", "phone": "[PHONE]"}
    return msa_text(acct).replace("Effective Date: 1 January 2021", "Effective Date: [DATE]").replace(
        "MASTER SERVICES AGREEMENT", "MASTER SERVICES AGREEMENT - TEMPLATE (NOT AN EXECUTED AGREEMENT)", 1)


def schedule_text():
    return """SCHEDULE 1 - DEFINED TERMS
Kestrel Systems Ltd Master Services Agreement terms. These definitions apply to every Master Services Agreement made on the Kestrel template unless a signed amendment for that agreement replaces a definition.

Schedule 1.1 Definition of Affiliate
"Affiliate" means, in relation to the Customer only, an entity that (a) is Controlled by the Customer and (b) is named in Annex 1-A (Approved Affiliates) of a Statement of Work in force. An entity that Controls the Customer, or is under common Control with the Customer, is not an Affiliate. The Supplier has no Affiliates for the purposes of the Agreement.

Schedule 1.2 Definition of Control
"Control" means direct ownership of more than fifty per cent (50%) of the voting shares of an entity. Indirect ownership, board representation or management agreements do not amount to Control.

Schedule 1.3 Definition of Fees
"Fees" means the fees stated in a Statement of Work, excluding expenses, taxes and service credits.

Schedule 1.4 Definition of Losses
"Losses" means losses, damages, costs and reasonable legal fees finally awarded by a court or agreed in a settlement approved by the indemnifying party. Losses do not include internal staff costs.

Schedule 1.5 Definition of Deliverables
"Deliverables" means the documents, software and other materials that a Statement of Work identifies as deliverables. Supplier pre-existing materials are not Deliverables.

Schedule 1.6 Definition of Business Day
"Business Day" means a day other than a Saturday, Sunday or public holiday in London, England.

Schedule 1.7 Definition of Confidential Information
"Confidential Information" means information disclosed by a party that is marked confidential or would reasonably be understood to be confidential. It excludes information that is public other than through breach of the Agreement.

Schedule 1.8 Definition of Effective Date
"Effective Date" means the date stated as the Effective Date on the first page of the executed agreement or amendment concerned.

Schedule 1.9 Definition of Intellectual Property Rights
"Intellectual Property Rights" means patents, copyright, database rights, trade marks, design rights and rights in confidential information, anywhere in the world.

Schedule 1.10 Definition of Statement of Work
"Statement of Work" means a statement of work signed by both parties under clause 2.1 of the Agreement.
"""


def playbook_text():
    return """FALLBACK CLAUSE PLAYBOOK - PRIVILEGED AND CONFIDENTIAL
Prepared by Kestrel in-house legal for internal negotiation use only. Legal advice; do not share outside the legal team or with any counterparty.

Part 1 Limitation of liability
Opening position: cap at the Fees paid or payable in the twelve (12) months preceding the claim (template clause 11.3). Fallback 1: eighteen (18) months of Fees. Fallback 2: two times (2x) twelve months of Fees, only with General Counsel approval. Never agree an uncapped liability for indirect loss.

Part 2 Indemnity
Opening position: IP indemnity for Deliverables only (template clause 12.1). Fallback 1: extend to the Customer's Affiliates as defined in Schedule 1. Never extend the indemnity to entities that Control the Customer.

Part 3 Termination
Opening position: ninety (90) days' notice for convenience (template clause 13.2). Fallback 1: sixty (60) days. Fallback 2: thirty (30) days with a termination fee equal to one month of Fees, Commercial Director approval required.

Part 4 Payment terms
Opening position: thirty (30) days (template clause 5.2). Fallback 1: forty-five (45) days. Sixty (60) days requires Finance approval.
"""


def law_table_text(accounts):
    rows = "\n".join(f"{a['id']} | {a['name']} | {a['law']} | {a['venue_short']}" for a in accounts)
    return f"""GOVERNING LAW AND VENUE TABLE
Kestrel Systems Ltd - executed Master Services Agreements. Maintained by legal operations. Where this table and an executed agreement differ, the executed agreement prevails.

Part 1 Governing law and venue by counterparty
Account | Counterparty | Governing law | Venue
{rows}
"""


def sow_text(acct):
    affiliates = "\n".join(f"- {a}" for a in acct["approved_affiliates"])
    conflict = ""
    if acct["sow_conflict"] == "express_override":
        conflict = ("\nSection 7 Liability for these Services\nThis Statement of Work expressly overrides clause 11.3 of the Agreement: "
                    f"for the Services under this Statement of Work only, each party's total aggregate liability shall not exceed "
                    f"USD {acct['sow_cap']:,}.\n")
    elif acct["sow_conflict"] == "no_override":
        conflict = ("\nSection 7 Liability for these Services\nThe parties intend that liability for the Services under this Statement "
                    f"of Work is limited to USD {acct['sow_cap']:,}.\n")
    return f"""STATEMENT OF WORK No. 1
Under Master Services Agreement No. {acct['msa_id']} between {SUPPLIER} and {acct['name']}.
Effective Date: {fmt_date(acct['sow_date'])}

Section 1 Services
Managed analytics platform operation, including hosting, monitoring and quarterly model reviews.

Section 2 Fees
Annual Fees: USD {acct['annual_fees']:,}, invoiced quarterly in advance.

Section 3 Term
This Statement of Work runs from its Effective Date until terminated in accordance with the Agreement.

Section 4 Service levels
Platform availability of 99.5% per calendar month, measured at the Supplier's network edge.

Section 5 Payment details
Bank: Harbour Mercantile Bank. IBAN {acct['iban']}. Remittance contact: {acct['finance_contact']}, {acct['finance_email']}.

Section 6 Annex 1-A Approved Affiliates
The following entities are Approved Affiliates of the Customer for the purposes of Schedule 1:
{affiliates}
{conflict}
SIGNED for {SUPPLIER} by {acct['supplier_signatory']}. SIGNED for {acct['name']} by {acct['signatory']}.
"""


def amendment1_text(acct):
    kind = acct["amd1_kind"]
    if kind == "termination":
        change = (f"1.1 Replacement of clause 13.2\nClause 13.2 of the Agreement is deleted in its entirety and replaced with the following: "
                  f"\"Either party may terminate this Agreement for convenience by giving not less than thirty (30) days' written notice "
                  f"to the other party.\"")
    elif kind == "payment":
        change = ("1.1 Replacement of clause 5.2\nClause 5.2 of the Agreement is deleted in its entirety and replaced with the following: "
                  "\"Invoices are payable within forty-five (45) days of the date of receipt of a valid invoice.\"")
    else:
        change = ("1.1 Replacement of the definition of Affiliate\nFor this Agreement only, the definition of \"Affiliate\" in Schedule 1 "
                  "is deleted and replaced with the following: \"Affiliate\" means, in relation to the Customer only, any entity that "
                  "Controls, is Controlled by, or is under common Control with the Customer.")
    return f"""AMENDMENT No. 1
to Master Services Agreement No. {acct['msa_id']} between {SUPPLIER} and {acct['name']}.
Effective Date: {fmt_date(acct['amd1_date'])}

Section 1 Changes
{change}

Section 2 General
2.1 Effect
Except as set out in this Amendment No. 1, the Agreement continues in full force and effect.

SIGNED for {SUPPLIER} by {acct['supplier_signatory']}. SIGNED for {acct['name']} by {acct['signatory']}.
"""


def amendment2_text(acct):
    if acct["amd2_form"] == "A":
        new_cap = ("Subject to clauses 11.1 and 11.2, each party's total aggregate liability arising out of or in connection with "
                   "this Agreement shall not exceed two times (2x) the Fees paid or payable in the twelve (12) months preceding the "
                   "event giving rise to the claim.")
    else:
        new_cap = ("Subject to clauses 11.1 and 11.2, each party's total aggregate liability arising out of or in connection with "
                   "this Agreement shall not exceed USD 5,000,000 (five million United States dollars) in aggregate.")
    return f"""AMENDMENT No. 2
to Master Services Agreement No. {acct['msa_id']} between {SUPPLIER} and {acct['name']}.
Effective Date: {fmt_date(acct['amd2_date'])}

Section 1 Changes
1.1 Replacement of clause 11.3
Clause 11.3 of the Agreement is deleted in its entirety and replaced with the following: "{new_cap}"

Section 2 General
2.1 Effect
Except as set out in this Amendment No. 2, the Agreement, as amended by Amendment No. 1, continues in full force and effect.

SIGNED for {SUPPLIER} by {acct['supplier_signatory']}. SIGNED for {acct['name']} by {acct['signatory']}.
"""


# --------------------------------------------------------------------------------------------
# Accounts
# --------------------------------------------------------------------------------------------

def build_accounts(rng):
    names = [f"{f} {s}" for f in _FIRST for s in _SECOND]
    rng.shuffle(names)
    accounts = []
    for i in range(N_ACCOUNTS):
        law, venue = LAWS[i % len(LAWS)]
        stem = names[i]
        name = f"{stem} {_SUFFIX[law]}"
        msa_date = date(2021, 1, 4) + timedelta(days=rng.randint(0, 900))
        signatory = rng.choice(_PEOPLE)
        slug = stem.lower().replace(" ", "-")
        accounts.append({
            "id": f"C{i + 1:03d}",
            "name": name,
            "short": stem,
            "msa_id": f"MSA-{msa_date.year}-{rng.randint(100, 999):03d}{i + 1:02d}",
            "msa_date": msa_date,
            "sow_date": msa_date + timedelta(days=rng.randint(7, 60)),
            "law": law,
            "venue": venue,
            "venue_short": venue.split(" have ")[0].split(" has ")[0].replace("disputes are finally resolved by ", ""),
            "annual_fees": rng.randrange(150_000, 2_400_000, 5_000),
            "msa_termination_days": 60 if rng.random() < 0.2 else 90,
            "signatory": signatory,
            "supplier_signatory": rng.choice([p for p in _PEOPLE if p != signatory]),
            "email": f"{signatory.split()[0].lower()}.{signatory.split()[-1].lower().replace(chr(39), '')}@{slug}.example",
            "phone": f"+44 20 7{rng.randint(100, 999)} {rng.randint(1000, 9999)}",
            "iban": f"GB{rng.randint(10, 99)} HMBK {rng.randint(1000, 9999)} {rng.randint(1000, 9999)} {rng.randint(1000, 9999)} {rng.randint(10, 99)}",
            "finance_contact": rng.choice(_PEOPLE),
            "finance_email": f"accounts@{slug}.example",
            "approved_affiliates": [f"{stem} {sfx}" for sfx in rng.sample(["Services Ltd", "Holdings BV", "Digital SAS", "Logistics GmbH", "Labs Inc."], 2)],
            "amd1_kind": None, "amd2_form": None, "sow_conflict": None, "sow_cap": None, "scanned": [],
        })

    # 12 accounts with Amendment No.2 (6 of each form), all of which also have Amendment No.1;
    # 6 more accounts with Amendment No.1 only.
    order = list(range(N_ACCOUNTS))
    rng.shuffle(order)
    cap_accounts, amd1_only = order[:12], order[12:18]
    amd1_kinds_cap = ["termination"] * 5 + ["payment"] * 5 + ["affiliate"] * 2
    amd1_kinds_only = ["termination"] * 4 + ["payment"] * 2
    for idx, kind in zip(cap_accounts, amd1_kinds_cap):
        accounts[idx]["amd1_kind"] = kind
    for n, idx in enumerate(cap_accounts):
        accounts[idx]["amd2_form"] = "A" if n % 2 == 0 else "B"
    for idx, kind in zip(amd1_only, amd1_kinds_only):
        accounts[idx]["amd1_kind"] = kind
    for idx in cap_accounts + amd1_only:
        a = accounts[idx]
        a["amd1_date"] = a["sow_date"] + timedelta(days=rng.randint(120, 400))
        if a["amd2_form"]:
            a["amd2_date"] = a["amd1_date"] + timedelta(days=rng.randint(90, 300))

    # SOW conflicts: one express override on an amended account, one non-override on an amended
    # account, one non-override on a plain account -- the precedence clause (2.2) decides each.
    accounts[cap_accounts[1]]["sow_conflict"], accounts[cap_accounts[1]]["sow_cap"] = "express_override", 750_000
    accounts[cap_accounts[2]]["sow_conflict"], accounts[cap_accounts[2]]["sow_cap"] = "no_override", 250_000
    accounts[order[20]]["sow_conflict"], accounts[order[20]]["sow_cap"] = "no_override", 400_000

    # Scanned: 20 executed MSAs, chosen so that 4 of the 12 cap-amended accounts are scanned,
    # plus 2 Amendment No.2 documents and 1 Amendment No.1.
    scanned_msas = cap_accounts[3:7] + order[18:34]
    for idx in scanned_msas:
        accounts[idx]["scanned"].append("MSA")
    for idx in cap_accounts[7:9]:
        accounts[idx]["scanned"].append("AMD2")
    accounts[amd1_only[0]]["scanned"].append("AMD1")
    return accounts


def operative_truth(acct):
    """The answer counsel would give -- for the eval only."""
    fees = acct["annual_fees"]
    if acct["amd2_form"] == "A":
        cap = {"text": "two times (2x) the Fees paid or payable in the twelve (12) months preceding the claim",
               "doc": "Amendment No. 2", "effective": acct["amd2_date"].isoformat(), "key_terms": ["2x"]}
    elif acct["amd2_form"] == "B":
        cap = {"text": "USD 5,000,000 in aggregate", "doc": "Amendment No. 2", "effective": acct["amd2_date"].isoformat(),
               "key_terms": ["5,000,000"]}
    else:
        cap = {"text": "the Fees paid or payable in the twelve (12) months preceding the claim", "doc": "MSA",
               "effective": acct["msa_date"].isoformat(), "key_terms": ["twelve (12) months"]}
    if acct["amd1_kind"] == "termination":
        term = {"days": 30, "doc": "Amendment No. 1", "clause": "13.2", "effective": acct["amd1_date"].isoformat()}
    else:
        term = {"days": acct["msa_termination_days"], "doc": "MSA", "clause": "13.2", "effective": acct["msa_date"].isoformat()}
    if acct["amd1_kind"] == "payment":
        pay = {"days": 45, "doc": "Amendment No. 1", "effective": acct["amd1_date"].isoformat()}
    else:
        pay = {"days": 30, "doc": "MSA", "effective": acct["msa_date"].isoformat()}
    affiliate = ("amended: controls, controlled by, or under common control" if acct["amd1_kind"] == "affiliate"
                 else "schedule 1: controlled by the Customer AND named in Annex 1-A; parents and sister companies excluded")
    return {
        "id": acct["id"], "name": acct["name"], "msa_id": acct["msa_id"], "annual_fees": fees,
        "msa_effective": acct["msa_date"].isoformat(), "law": acct["law"], "venue": acct["venue_short"],
        "cap": cap, "termination_convenience": term, "payment_terms": pay, "affiliate": affiliate,
        "approved_affiliates": acct["approved_affiliates"], "sow_conflict": acct["sow_conflict"], "sow_cap": acct["sow_cap"],
        "amendment1": acct["amd1_kind"], "amendment2": acct["amd2_form"], "scanned": acct["scanned"],
        "superseded_clauses": (["11.3"] if acct["amd2_form"] else []) + (
            ["13.2"] if acct["amd1_kind"] == "termination" else ["5.2"] if acct["amd1_kind"] == "payment" else []),
    }


def main():
    rng = random.Random(SEED)
    accounts = build_accounts(rng)
    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True)
    src_dir = HERE / "source_text"
    if src_dir.exists():
        shutil.rmtree(src_dir)
    src_dir.mkdir()

    manifest = []

    def emit(filename, text, *, account=None, doc_type, title, effective, scanned=False, privileged=False):
        path = OUT_DIR / filename
        tier = None
        if scanned:
            pages, tier = write_scanned_pdf(path, text, seed=zlib.crc32(f'{SEED}:{filename}'.encode()))
            (src_dir / (Path(filename).stem + ".txt")).write_text(text, encoding="utf-8")
        else:
            pages = write_text_pdf(path, text)
        manifest.append({"file": filename, "account": account["id"] if account else None,
                         "counterparty": account["name"] if account else None, "doc_type": doc_type, "title": title,
                         "effective_date": effective, "scanned": scanned, "scan_quality": tier, "privileged": privileged,
                         "pages": pages})

    emit("KESTREL_MSA_Template.pdf", template_text(), doc_type="TEMPLATE", title="MSA template (not executed)", effective=None)
    emit("Schedule_1_Defined_Terms.pdf", schedule_text(), doc_type="SCHEDULE", title="Schedule 1 - Defined Terms", effective=None)
    emit("Fallback_Clause_Playbook.pdf", playbook_text(), doc_type="PLAYBOOK", title="Fallback clause playbook",
         effective=None, privileged=True)
    emit("Governing_Law_and_Venue_Table.pdf", law_table_text(accounts), doc_type="TABLE", title="Governing law and venue table",
         effective=None)

    for a in accounts:
        stem = f"{a['id']}_{a['short'].replace(' ', '_')}"
        emit(f"{stem}_MSA.pdf", msa_text(a), account=a, doc_type="MSA", title=f"MSA {a['msa_id']}",
             effective=a["msa_date"].isoformat(), scanned="MSA" in a["scanned"])
        emit(f"{stem}_SOW1.pdf", sow_text(a), account=a, doc_type="SOW", title="Statement of Work No. 1",
             effective=a["sow_date"].isoformat())
        if a["amd1_kind"]:
            emit(f"{stem}_Amendment1.pdf", amendment1_text(a), account=a, doc_type="AMENDMENT", title="Amendment No. 1",
                 effective=a["amd1_date"].isoformat(), scanned="AMD1" in a["scanned"])
        if a["amd2_form"]:
            emit(f"{stem}_Amendment2.pdf", amendment2_text(a), account=a, doc_type="AMENDMENT", title="Amendment No. 2",
                 effective=a["amd2_date"].isoformat(), scanned="AMD2" in a["scanned"])

    (OUT_DIR / "manifest.json").write_text(json.dumps({"supplier": SUPPLIER, "documents": manifest}, indent=1), encoding="utf-8")
    truth = [operative_truth(a) for a in accounts]
    (HERE / "ground_truth.json").write_text(json.dumps(truth, indent=1), encoding="utf-8")
    n_scanned = sum(d["scanned"] for d in manifest)
    print(f"{len(manifest)} documents ({n_scanned} scanned) for {len(accounts)} accounts in {OUT_DIR}")
    print(f"Amendment No.2: {sum(1 for a in accounts if a['amd2_form'])} accounts; "
          f"Amendment No.1: {sum(1 for a in accounts if a['amd1_kind'])}; SOW conflicts: "
          f"{sum(1 for a in accounts if a['sow_conflict'])}")


if __name__ == "__main__":
    main()
