# SPDX-License-Identifier: MIT
# Copyright (c) 2026 mcp-tool-shop
"""Canon database gates. Surface is the row. A hole is a null occupant.

WHY THIS EXISTS. Consult #13 / build #13. W3-IDENTITY.md names seventeen
elements. The profile default that still sits on restylize_views /
texpass_brush named six. Nothing refused the generation. Four arcs then
repaired composition downstream of paint that was wrong at the source
(E50 ordinary painted texels; E51 fills that did not move the eye;
#12 no geometry to snap to; #11 plates that agree and are wrong).

THE THESIS, ATTACKED.

  ELEMENT is the wrong primary key. N17 was not on the N1-N16 list;
  reading that list could not reveal the grip. A SURFACE list with a
  nullable occupant makes the hole a row. Coverage is then
  (surfaces that have an occupant) / (surfaces that must), not a
  fight about pixels we cannot segment (#12: one PBR material,
  13,715 islands, palette blind to gold-against-leather).

  Where surfaces come from: a human walks the reference (or the clay,
  for forward-authored subjects) once. Not geometry, not palette
  bands, not atlas islands. The ratification of that list is the
  gate, not a formality.

  Joints are first-class. Adjacency is the pair of surface ids;
  the joint row is the cut (armhole, boot-top, grip/guard). The
  joint is not a fifth garment. Sleeveless is expressed by occupying
  upper_arm with kind=bare and forbidding the word sleeve (except
  inside sleeveless).

  Prompt coverage is case-insensitive phrase substring with a
  negation window and a sleeve/sleeveless word rule. It cannot
  catch a paraphrase ("bald warrior" for "a bald head") or a
  synonym. Semantic matching would put a model inside a gate.
  Exact-with-negation is the honest check: it would have refused
  the six-element default; it will not refuse a clever rewrite.

THE ROUTER (build #18 / #20). canon_gate is the component every
spend asks: what does the canon say, for THIS subject, at THIS
scope, and is this prompt covered? It refuses when the answer is
not covered, and it refuses when there is no answer at all.

FAIL-CLOSED (#20). An optional `if args.canon` is not a gate. A
missing flag is the same defect as a shell chain that can drop the
check. require_canon is the spend helper: silence is dead. The
escape for a subject that genuinely has no surfaces is census-
backed `--no-canon --subject NAME`. `--no-canon` on a subject that
HAS surfaces is a refuse (the checkbox trap). A run that proceeds
ungated prints `[canon] UNGATED:` and names the identity-only
subject.

THE BOUNDARY. The gate stands in front of every file that AUTHORS
a spend (restylize_views, texpass_brush, brush_cloud_step,
e12_pair_cloud_step). The transport (MCP submit, texpass_loop.ps1)
does not re-check. Submission-time theatre is declined: if the
graph was refused, there is nothing licensed to post.

  Resolve     subject id -> file over SEARCH_PATH + CENSUS_ROWS.
              GALLEON/DRAGON/LOGO/E10-LAYER refuse by name
              (identity exists, surfaces missing).
  Cover both  canon ⊆ prompt (exists) and prompt ⊆ canon (missing).
              Reverse is armed only when legal_clauses is declared.
              Unlicensed residue refuses. No warn verdict.
  Scope       subject | view:ID | stroke:ID. A scope names surface
              ids. No declaration is no answer. Boxes stay unbound
              (s3_sheet_regions.json is PROPOSALS; verify --regions
              is still free text). The human declares the id list
              once per subject per view. Geometry and colour cannot
              name a surface here (one PBR, 13,715 islands). A
              phrase belonging to a surface OUTSIDE the declared
              list is a refusal too if present (E64;
              out_of_scope_hits) - not just a missing requirement.
              subject scope has nothing outside it by definition
              and is never affected.
  Version     schema 1 still loads. schema > SCHEMA_MAX is a stale
              consumer. Schema 2 adds legal_clauses and scopes.
  Binding     tools/canon_bind.py. A surface is a face set. Empty
              faces are 0.00% of the figure. Names stay on the
              surfaces file.

WHAT THIS DOES NOT COVER.

  Paraphrase and synonym matching. Semantic matching puts a model
  inside a gate. Kind templates, occupant filling, IDENTITY ->
  surfaces emission, spatial box binding, and the element-count
  readout are tools/canon_worksheet.py (t93). Per-view --prompts
  stems are not auto-checked until a view scope exists. Deriving
  a prompt from the canon is still refused. s3_sheet_regions
  names are not surface ids. e37_fire_repaints is a REPLAY of a
  recorded prompt: refuse_uncovered would halt a faithful replay
  the moment the canon moved under it (t87: ARMB 16/17 -> 14/19).
  report_replay_drift reports and does not refuse. ig2mv is a
  different backbone with no subject binding; it is not this
  gate. The MCP transport is not a second gate.

  python tools/canon_gate.py resolve --subject GALLEON
  python tools/canon_gate.py check --subject W3 --prompt "..." --scope subject

  Two files, one pin, neither generated from the other. IDENTITY.md
  keeps the arguments a JSON row cannot hold (four reasons the grip
  is leather; one argument recorded as unused). The JSON is what
  tools load. T87 pins: every IDENTITY NAMED phrase is an occupant
  or a blocked_addition; every JSON occupant/blocked phrase with an
  N-/L- id appears in the NAMED table. Hole rows exist only in JSON.

  sdlab/projects/facet-assets is a finished-image rubric
  (constitution.json) with empty terminology stubs. It has no
  per-element identity. No bridge. Wrong layer.

  Verification is never hand-set. `verify` writes a sidecar from a
  measurement (CIE76 Lab dE, same transform as e08_deltaE.py /
  palette_gate.py). The surfaces file does not carry a grade.

CALIBRATION CLAIM (run --selftest; T87 pins the same numbers).
  profiles/character.json restylize prompt contains exactly 5 of the
  W3 NAMED phrases (article-stripped). Was 6 until the kilt ruling
  renamed N8/N9; the live default still says skirt. The ARMB
  workflow (stroke_1_y+090_e+00_workflow.json) was 16 of 17 when
  recorded (missing N17 only). The canon then moved under the
  frozen string: NAMED 17->19 (N18/N19) then the kilt rename, so
  the same bytes now hit 14 of 19 (miss N8, N9, N17, N18, N19).
  t87 artifacts pins the sha256 and the 14. The numerators moved
  because the canon was corrected, not because the recording did.
  The brief's "six" was the profile default, not that file.

  W3_NAMED is 19 (the NAMED table). Completing the canon widened
  the gap without the profile default moving a character, which
  is why the ratio is computed and never stored.

  python tools/canon_gate.py --selftest

DEPENDS_ON AND THE COLLISION LAW (E62, schema patch).

  depends_on. A surface row (or joint) may carry
  depends_on: [<parent occupant id>] - a layering relation spelled
  as a parented edge rather than more prose on the child occupant.
  A1's vest_torso/vest_skirt (occupant N1) depend on N2 (the
  shirt): the vest layers OVER the shirt. Validated at load time
  (unknown parent id refuses; self-dependency refuses);
  depends_on_pairs(doc) resolves the edges to occupant-id pairs,
  collapsed across every surface a shared occupant sits on. Consumed
  by tools/canon_compose.py's compose(), never by this file - the
  gate validates the relation exists and is well-formed, the
  composer is what respects it when building a sentence. DRAFT on
  A1 until the Director ratifies it at the fold; the field is
  schema, not a canon ratification mechanism, so it carries no
  ratify flag of its own (see a1.surfaces.json's own inline notes).

  collision_hits(doc). A forbidden token (occ.forbidden) is a
  collision - and refuses at load time - when EITHER branch fires.
  BRANCH M (mechanical): the token, matched by the gate's OWN
  matcher (_forbidden_matches - the exact function forbidden_hits()
  calls, including the real SLEEVE object, never a re-derived
  pattern), fires inside another licensed phrase of the SAME
  subject. W3 stays legal: forbidding "sleeve" fires on nothing
  among W3's phrases, because the SLEEVE lookahead exempts its one
  "sleeveless" mention and nothing else licensed carries the word.
  BRANCH D (declared): doc['protected_tokens'] ({token: reason})
  names a token this subject protects regardless of what Branch M
  can see - built because a subject's protection is not always
  DERIVABLE from its phrases. A1's shirt sleeves are real surfaces
  but the word "sleeve" appears in no A1 occupant phrase ("a cream
  high-collared shirt" under-names them), so Branch M alone would
  ALLOW forbidden:["sleeve"] on A1; Branch D's declaration is what
  stops that mistake. Two subjects, two reasons, kept distinct: W3
  may forbid "sleeve" (nothing licensed has a true one); A1 may not
  (its sleeves are real and under-named).

  python tools/canon_gate.py --selftest    # both branches proven

OUT-OF-SCOPE REFUSAL (E64, view-scope fill).

  The requiring direction (scope_surface_ids + required_phrases, E59)
  narrows what a scope DEMANDS. It was silent on what a scope PROHIBITS:
  a prompt composed for the wrong camera is a strict superset of any
  narrower scope's requirements, so it satisfied that check trivially.
  E63's own Arm P is the measured instance - composed at view='front' for
  yaw 135/225 - and the reason it could not be caught sooner is exactly
  this: A1 declared no scopes.views at all, so canon_gate.check_prompt
  could not be asked "view:3" in the first place.

  out_of_scope_hits(doc, prompt, scope_ids). At a declared view/stroke
  scope, a prompt-provenance occupant phrase whose occupant owns NO surface
  inside scope_ids is now a refusal if PRESENT. Checked generically, by
  surface membership only - this file carries no notion of "face" or any
  other subject-specific vocabulary (that lives in canon_compose.py; see
  its own module docstring for why style_face, a legal_clause rather than a
  surface, needs a different mechanism entirely - a clause names no surface
  id, so scope-narrowing by surface id has no honest way to gate it here).
  scope_ids is None at subject scope (nothing is "outside" the whole
  subject by definition), so out_of_scope_hits always returns [] there -
  every existing spend site (restylize_views.py, texpass_brush.py,
  brush_cloud_step.py, all via require_canon at subject scope) is
  unaffected; the mechanism only activates for a caller that passes
  scope="view:ID"/"stroke:ID", which nothing did before this arc.

  Folded into check_prompt()'s own `ok`: a new `out_of_scope` list sits
  beside `missing`/`forbidden`/`unlicensed` in its return dict, and
  refuse_uncovered()'s ANDON message names it alongside the other three so
  a spend-site failure is never silent about which check fired.

  python tools/canon_gate.py --selftest    # out-of-scope refusal proven

YES/NO INTERVALS.

  coverage          named / prompt_surfaces. Occupancy, not ratification.
                    ratified / prompt_surfaces is the spend number.
                    A drafted row (ratify: true) stays in named and
                    sits in unratified_ids. Holes sit in the denominator.
  prompt check      ratified occupant/blocked phrases must occur.
                    Unratified phrases are named, not required.
                    Forbidden words still fire on every row.
                    Negation window: 24 chars.
                    Schema 2 reverse: residue after licensed spans
                    (occupant phrases + blocked + legal_clauses)
                    refuse. Same two verdicts as #17: refuse or
                    report. Unlicensed is a refuse.
                    A legal_clause marked required:true (E59 Stage
                    0) must also occur, at every scope — folded
                    into the same missing list, same refusal shape
                    as a missing ratified occupant phrase. Unmarked
                    clauses (the default) stay licensed-but-optional,
                    unchanged.
                    At a declared view/stroke scope (E64), an
                    occupant phrase whose surfaces are ALL outside
                    that scope's list is now ALSO a refusal if
                    present — out_of_scope, checked by surface
                    membership only (no face/subject-specific
                    vocabulary in this file — see
                    out_of_scope_hits()). subject scope is never
                    affected: scope_ids is None there, so nothing
                    is "outside" it. Closes the E63 confound: a
                    prompt composed for the wrong camera is a
                    SUPERSET of what a narrower scope requires, so
                    it satisfied the requiring-only check trivially;
                    presence of its extra, out-of-scope content is
                    what this catches.
  occupancy         one prompt occupant per surface_id. A blocked
                    addition naming a surface that already has a
                    prompt occupant is the predicted-drop class,
                    recorded, not installed.
  verify            sidecar only. median Lab dE; state landed if
                    median <= 2.3, missed if median > 10, else
                    uncertain. Never written into the surfaces file.

  python tools/canon_gate.py coverage --canon canon/w3.surfaces.json
  python tools/canon_gate.py check --canon canon/w3.surfaces.json --prompt "..."
  python tools/canon_gate.py pin-identity --canon canon/w3.surfaces.json
  python tools/canon_gate.py verify --canon C --twin T --reference R --regions J
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile

import numpy as np
from PIL import Image

_TOOLS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.dirname(_TOOLS)
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)

TOOL_VERSION = "1.0.0"
SCHEMA_MIN = 1
SCHEMA_MAX = 2
# SCHEMA is the consumer's understood ceiling. A file above it is a stale
# consumer, not a bad file. Schema-1 files still load.
SCHEMA = SCHEMA_MAX
NEGATION = re.compile(r"\b(no|not|without|lacking)\b", re.I)
SLEEVE = re.compile(r"\bsleeve(?!less)\b", re.I)
NAMED_ROW = re.compile(
    r"^\|\s*([A-Z]\d+)\s*\|\s*(.*?)\s*\|", re.M)
ARTICLE = re.compile(r"^a\s+", re.I)
# Residue stopwords only. Not a style allowlist and not framing. "holding"
# and "burly" stay off this list on purpose: they are declared on the subject
# as legal_clauses or they are unlicensed.
# SPATIAL PREPOSITIONS JOINED 2026-08-18 (E60 fold). A preposition carries no
# material claim - it says where one declared thing sits relative to another -
# and "on" was already admitted, so excluding "over" was an inconsistency
# rather than a policy. It was a load-bearing one: A1's reference recipe joins
# the two garments with "over", the gate refused it, and a composer built
# without it rendered the sleeveless vest as a full-sleeved coat at 2 of 3
# seeds (E60). Licensing a preposition cannot admit an undeclared material.
STOP = re.compile(
    r"\b(a|an|the|with|and|or|of|on|in|at|to|for|from|by|as|"
    r"over|under|beneath|above|below|behind|beside|across|around|through|"
    r"his|her|its|their|this|that|each)\b", re.I)
DE_LANDED = 2.3
DE_MISSED = 10.0
NEG_WINDOW = 24
# A negator binds inside its own clause, so the look-back stops at the
# nearest clause boundary as well as at NEG_WINDOW chars.
CLAUSE_END = re.compile(r"[,.;]")
# "staging" joined 2026-08-17 (E57 fold): shot clauses - backdrop, no weapons,
# no held objects, clear silhouette - are neither the paint nor the subject.
# A1's ratified canon carries four; census FIRED on the ratified file first.
CLAUSE_CLASSES = ("style", "framing", "staging")
SEARCH_PATH = (os.path.join(_REPO, "canon"),)

# Article-stripped NAMED phrases in the profile default (measured).
#
# W3_NAMED is 19 (the NAMED table). The two live numerators DID move, and
# that is the finding: the profile default went 6 -> 5 when the garment
# was ruled a kilt (the prompt still says skirt); the frozen ARMB string
# went 16 -> 14 for the same rename plus the N18/N19 draft sitting under
# a recording that never named them. Completing the canon WIDENED the
# gap. Numerators stay pinned separately from the total; the ratio is
# never stored, only computed.
#
# 6 -> 5 on 2026-08-17: the Director ruled the garment is a KILT, not a skirt.
# The live default still says skirt, so renaming the canon cost a hit without
# anyone touching the prompt - 6/17 -> 6/19 -> 5/19. Every canon repair so far
# has WIDENED this gap, which is what a specimen is supposed to do.
PROFILE_DEFAULT_HITS = 5
ARMB_HITS = 14
W3_NAMED = 19


class Andon(ValueError):
    pass


def _andon(msg):
    raise Andon("ANDON: " + msg)


def to_lab(rgb):
    """sRGB -> Lab. Verbatim e08_deltaE / palette_gate. T87 pins identity."""
    c = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    M = np.array([[0.4124564, 0.3575761, 0.1804375],
                  [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]])
    xyz = c @ M.T / np.array([0.95047, 1.0, 1.08883])
    e, k = 216 / 24389, 24389 / 27
    fx = np.where(xyz > e, np.cbrt(xyz), (k * xyz + 16) / 116)
    return np.stack([116 * fx[..., 1] - 16,
                     500 * (fx[..., 0] - fx[..., 1]),
                     200 * (fx[..., 1] - fx[..., 2])], axis=-1)


def load_canon(path):
    if not os.path.isfile(path):
        _andon("no canon %s" % path)
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    if not isinstance(doc, dict):
        _andon("canon must be an object")
    try:
        ver = int(doc.get("schema", -1))
    except (TypeError, ValueError):
        ver = -1
    if ver < SCHEMA_MIN:
        _andon("canon schema %r is not >= %d" % (doc.get("schema"), SCHEMA_MIN))
    if ver > SCHEMA_MAX:
        _andon("stale consumer: canon schema %d > %d" % (ver, SCHEMA_MAX))
    if "surfaces" not in doc or not isinstance(doc["surfaces"], list):
        _andon("canon needs a surfaces list")
    ids = []
    for i, s in enumerate(doc["surfaces"]):
        if not isinstance(s, dict) or not isinstance(s.get("id"), str) or not s["id"]:
            _andon("surface %d needs id" % i)
        if s["id"] in ids:
            _andon("duplicate surface id %s" % s["id"])
        ids.append(s["id"])
        occ = s.get("occupant")
        if occ is not None:
            if not isinstance(occ, dict):
                _andon("surface %s occupant must be object or null" % s["id"])
            if occ.get("id") is not None and (
                    not isinstance(occ["id"], str) or not occ["id"]):
                _andon("surface %s occupant id must be a non-empty string" % s["id"])
            if occ.get("phrase") is not None and not isinstance(occ["phrase"], str):
                _andon("surface %s occupant phrase must be string or null" % s["id"])
            forb = occ.get("forbidden")
            if forb is not None:
                if (not isinstance(forb, list)
                        or any(not isinstance(w, str) or not w.strip() for w in forb)):
                    _andon("surface %s occupant forbidden must be a list of non-empty strings"
                           % s["id"])
    joints = doc.get("joints")
    if joints is not None:
        if not isinstance(joints, list):
            _andon("joints must be a list")
        for i, j in enumerate(joints):
            if not isinstance(j, dict):
                _andon("joint %d must be an object" % i)
            if j.get("phrase") is not None and not isinstance(j["phrase"], str):
                _andon("joint %s phrase must be string or null" % j.get("id"))
            if j.get("a") not in ids or j.get("b") not in ids:
                _andon("joint %s names unknown surfaces" % j.get("id"))
    blocked = doc.get("blocked_additions")
    if blocked is not None:
        if not isinstance(blocked, list):
            _andon("blocked_additions must be a list")
        for i, b in enumerate(blocked):
            if not isinstance(b, dict):
                _andon("blocked_addition %d must be an object" % i)
            if b.get("id") is not None and not isinstance(b["id"], str):
                _andon("blocked_addition %d id must be a string" % i)
            if b.get("phrase") is not None and not isinstance(b["phrase"], str):
                _andon("blocked_addition %d phrase must be string or null" % i)
    _validate_router_fields(doc, ids)
    # E62: depends_on (schema) and protected_tokens (Branch D schema) are
    # validated structurally first, then collision_hits() runs both branches
    # unconditionally - every canon file gets this check for free on every
    # load, which is what makes "every existing canon file validates
    # unchanged" a real anchor rather than an assumption.
    _validate_depends_on(doc, _occupant_ids(doc))
    _validate_protected_tokens(doc)
    hits = collision_hits(doc)
    if hits:
        _andon("forbidden token collides with a licensed phrase or a "
               "declared protection: %s" % hits)
    return doc


def _validate_router_fields(doc, ids):
    """Schema 2 fields. Legal on schema 1 if present; required of nothing."""
    if "legal_clauses" in doc:
        if not isinstance(doc["legal_clauses"], list):
            _andon("legal_clauses must be a list")
        cids = []
        for i, c in enumerate(doc["legal_clauses"]):
            if (not isinstance(c, dict)
                    or not isinstance(c.get("id"), str) or not c["id"]
                    or not isinstance(c.get("phrase"), str)):
                _andon("legal_clause %d needs id and phrase" % i)
            if c["id"] in cids:
                _andon("duplicate legal_clause id %s" % c["id"])
            cids.append(c["id"])
            cls = c.get("class", "style")
            if cls not in CLAUSE_CLASSES:
                _andon("legal_clause %s class %r is not one of %s"
                       % (c["id"], cls, "/".join(CLAUSE_CLASSES)))
            if "required" in c and not isinstance(c["required"], bool):
                _andon("legal_clause %s required must be a bool, got %r"
                       % (c["id"], c["required"]))
    if "scopes" not in doc:
        return
    if not isinstance(doc["scopes"], dict):
        _andon("scopes must be an object")
    for bucket_name in ("views", "strokes"):
        bucket = doc["scopes"].get(bucket_name)
        if bucket is None:
            continue
        if not isinstance(bucket, dict):
            _andon("scopes.%s must be an object" % bucket_name)
        for name, rec in bucket.items():
            if not isinstance(rec, dict):
                _andon("scopes.%s.%s must be an object" % (bucket_name, name))
            surfs = rec.get("surfaces")
            if surfs is None:
                continue
            if not isinstance(surfs, list):
                _andon("scopes.%s.%s.surfaces must be a list"
                       % (bucket_name, name))
            for sid in surfs:
                if sid not in ids:
                    _andon("scopes.%s.%s names unknown surface %s"
                           % (bucket_name, name, sid))


def prompt_surfaces(doc):
    """Surfaces that belong in the coverage denominator."""
    out = []
    for s in doc["surfaces"]:
        occ = s.get("occupant")
        if occ is None:
            out.append(s)
            continue
        prov = occ.get("provenance")
        if prov == "prompt":
            out.append(s)
    return out


def is_named(s):
    occ = s.get("occupant")
    if occ is None:
        return False
    if occ.get("phrase"):
        return True
    if occ.get("kind") == "bare":
        return True
    return False


def is_unratified(s):
    occ = s.get("occupant") or {}
    return occ.get("ratify") is True


def coverage(doc):
    """Occupancy is not ratification. Both numbers are returned.

    `coverage` stays named/prompt_surfaces so a drafted row is still a
    filled hole. `ratified` / `ratified_coverage` are what a spend may
    treat as the Director's canon. A 1.0000 occupancy with unratified
    rows is not done.
    """
    ps = prompt_surfaces(doc)
    if not ps:
        _andon("no prompt-relevant surfaces")
    named = [s for s in ps if is_named(s)]
    holes = [s for s in ps if s.get("occupant") is None]
    unrat = [s for s in ps if is_unratified(s)]
    ratified = [s for s in named if not is_unratified(s)]
    n_ps = len(ps)
    return {
        "subject": doc.get("subject"),
        "prompt_surfaces": n_ps,
        "named": len(named),
        "holes": len(holes),
        "hole_ids": [s["id"] for s in holes],
        "coverage": float(len(named)) / float(n_ps),
        "unratified": len(unrat),
        "unratified_ids": [s["id"] for s in unrat],
        "ratified": len(ratified),
        "ratified_coverage": float(len(ratified)) / float(n_ps),
        "denominator": "prompt-relevant surfaces (prompt provenance or null occupant); mesh/style excluded",
    }


def _neg_window(hay, i):
    """The look-back a negator may bind across: NEG_WINDOW chars, cut at the
    nearest clause boundary.

    THE CUT IS THE FIX (E60 Stage 1, reproduced). A flat character window
    lets an adjacent list item's own negator leak forward. In A1-RECIPE.json's
    positive_text the 24 chars before "no held objects" are
    "l features, no weapons, " - the `no` that fires belongs to the PRECEDING
    item - so two of A1's three staging clauses read absent while textually
    present and unnegated.

    DECLARED BOUNDARY. This trades one error for its opposite: a negator that
    distributes over a list - "without a sword, a shield" - now reads the
    second item as present. That form was never reliably handled, because the
    flat window only reached it when the intervening items fit inside 24
    characters; it was a property of item lengths, not a design. The direction
    kept is the one a gate cares about: the flat window's failure is a false
    REFUSAL of a prompt that carries its required phrase, and this one's is a
    false accept of a form the corpus does not contain.
    """
    w = hay[max(0, i - NEG_WINDOW):i]
    last = None
    for m in CLAUSE_END.finditer(w):
        last = m
    return w if last is None else w[last.end():]


def _present(phrase, prompt):
    """True if phrase occurs and is not negated in the preceding window."""
    p = phrase.strip()
    if not p:
        return False
    hay = prompt.lower()
    needle = p.lower()
    start = 0
    while True:
        i = hay.find(needle, start)
        if i < 0:
            return False
        if not NEGATION.search(_neg_window(hay, i)):
            return True
        start = i + 1


def required_phrases(doc, scope_ids=None):
    out = []
    for s in doc["surfaces"]:
        if scope_ids is not None and s["id"] not in scope_ids:
            continue
        occ = s.get("occupant") or {}
        ph = occ.get("phrase")
        if ph and occ.get("provenance") == "prompt":
            out.append((s["id"], ph))
    for b in doc.get("blocked_additions") or []:
        if not b.get("phrase"):
            continue
        onto = b.get("onto")
        if scope_ids is not None and onto not in scope_ids:
            continue
        out.append(("blocked:%s" % b.get("id"), b["phrase"]))
    return out


def _forbidden_matches(word, text):
    """The gate's OWN token-matching semantics for one forbidden word against
    one span of text - factored out of forbidden_hits() (behavior-preserving;
    the two branches below are byte-identical to that function's prior inline
    form) so collision_hits() (E62 fence 2, Branch M) uses EXACTLY this
    logic, never a re-implementation or a pattern quoted in markdown (the
    charter's own correction, 2026-08-18: the first spec draft quoted this
    pattern and lost its word boundaries to the fold tooling - the fix is to
    call the compiled SLEEVE object directly, here and in collision_hits,
    rather than re-deriving anything). 'sleeve' routes through the SLEEVE
    lookahead (exempts 'sleeveless'); every other word is a \\b-bounded
    regex."""
    if word.lower() == "sleeve":
        return bool(SLEEVE.search(text))
    return bool(re.search(r"\b%s\b" % re.escape(word), text, re.I))


def forbidden_hits(doc, prompt):
    hits = []
    for s in doc["surfaces"]:
        occ = s.get("occupant") or {}
        for w in occ.get("forbidden") or []:
            if _forbidden_matches(w, prompt):
                hits.append((s["id"], w))
    return hits


def _occupant_ids(doc):
    """Every occupant id declared anywhere in doc['surfaces']. E62 shared
    helper - depends_on validation and depends_on_pairs() both need the same
    known-occupant set, and building it twice would be two chances for the
    two to disagree about what 'known' means."""
    ids = set()
    for s in doc["surfaces"]:
        occ = s.get("occupant")
        if occ and occ.get("id"):
            ids.add(occ["id"])
    return ids


def _validate_depends_on(doc, occ_ids):
    """E62 schema: a surface row (or joint) may carry
    depends_on: [<parent occupant id>] - 'vest_torso/vest_skirt depend on
    N2' (charter). Refuses (raise, not assert - E22's law) when an entry
    names an occupant id no occupant in this doc declares, or when a row
    depends on its own occupant - a relation cannot depend on itself.

    Checked on BOTH surfaces and joints, because the charter's schema line
    names both locations. Only SURFACES carry real E62 data today (A1's two
    vest rows) - a joint's depends_on is licensed by this validator and
    consulted by nothing: canon_compose.py's fence-1 check only reads
    surface-level depends_on (see depends_on_pairs() below and that file's
    own module docstring). Licensing the field on joints without requiring
    or consuming it there matches this repo's own 'over is licensed, never
    required' shape, applied to a schema location rather than a word.
    """
    def _check(owner_kind, owner_id, self_occ_id, dep):
        if dep is None:
            return
        if not isinstance(dep, list):
            _andon("%s %s depends_on must be a list" % (owner_kind, owner_id))
        for parent in dep:
            if not isinstance(parent, str) or not parent:
                _andon("%s %s depends_on entries must be non-empty strings, "
                       "got %r" % (owner_kind, owner_id, parent))
            if parent not in occ_ids:
                _andon(
                    "%s %s depends_on names unknown occupant %r (known "
                    "occupants: %s)" % (owner_kind, owner_id, parent,
                                        sorted(occ_ids)))
            if self_occ_id and parent == self_occ_id:
                _andon("%s %s depends_on names its own occupant %r - a "
                       "relation cannot depend on itself"
                       % (owner_kind, owner_id, parent))

    for s in doc["surfaces"]:
        occ = s.get("occupant") or {}
        _check("surface", s["id"], occ.get("id"), s.get("depends_on"))
    for j in doc.get("joints") or []:
        _check("joint", j.get("id"), None, j.get("depends_on"))


def depends_on_pairs(doc):
    """Every depends_on edge as a set of frozenset({child_id, parent_id})
    pairs, collapsed across every surface a shared occupant sits on (E62). A
    relation is between two OCCUPANTS, not between two surfaces: N1 sits on
    both vest_torso and vest_skirt, both declaring depends_on: ["N2"]; this
    collapses to ONE edge frozenset({"N1", "N2"}), not two. Surfaces only -
    see _validate_depends_on's note on why joints are validated but not
    consulted here."""
    pairs = set()
    for s in doc["surfaces"]:
        occ = s.get("occupant")
        if not occ or not occ.get("id"):
            continue
        child = occ["id"]
        for parent in s.get("depends_on") or []:
            if parent != child:
                pairs.add(frozenset((child, parent)))
    return pairs


def _validate_protected_tokens(doc):
    """E62 fence 2, Branch D schema: doc['protected_tokens'] is a
    {token: reason} object, both strings, both non-empty. Structural check
    only - collision_hits() below is what actually consults it against a
    subject's forbidden declarations."""
    pt = doc.get("protected_tokens")
    if pt is None:
        return
    if not isinstance(pt, dict):
        _andon("protected_tokens must be an object of token -> reason")
    for k, v in pt.items():
        if not isinstance(k, str) or not k:
            _andon("protected_tokens key must be a non-empty string, got %r" % (k,))
        if not isinstance(v, str) or not v.strip():
            _andon("protected_tokens[%r] reason must be a non-empty string" % (k,))


def collision_hits(doc):
    """E62 fence 2 (corrected spec, c3da18e) - two branches, and neither is
    `if needle in haystack`. A forbidden token is a collision on this
    subject when EITHER branch fires.

    BRANCH M (mechanical): _forbidden_matches - the exact function
    forbidden_hits() itself calls, never a re-implementation - fires the
    forbidden token inside a licensed phrase of the same subject
    (licensed_phrases(), the gate's own full aggregate: occupant phrases,
    blocked additions, legal_clauses, joint phrases). This is the W3 case
    run in reverse: W3's "a dark green knitted sleeveless tunic" plus
    forbidden:["sleeve"] on the bare-arm surfaces is LEGAL, because the
    SLEEVE lookahead exempts "sleeveless" while naive `"sleeve" in phrase`
    is True and a substring law would refuse W3's own ratified prompt.

    BRANCH D (declared): doc['protected_tokens'] names a token this subject
    protects regardless of what Branch M can see. Exists because a
    subject's protection is not always DERIVABLE from its phrases -
    measured at spec-correction time (reconfirmed by this arc's selftest):
    the SLEEVE matcher fires on NONE of A1's licensed phrases (the shirt
    occupant's phrase is "a cream high-collared shirt" - no literal
    "sleeve" token), so Branch M alone would ALLOW forbidden:["sleeve"] on
    A1, and a later prompt naming the shirt's real sleeves would then be
    wrongly refused - the exact case this law exists to prevent. Declared,
    not derived: this function never infers protection from a surface NAME
    (a name is not a licensed phrase) and implements no third mechanism.
    """
    hits = []
    licensed = licensed_phrases(doc)
    protected = {k.lower(): v for k, v in (doc.get("protected_tokens") or {}).items()}
    for s in doc["surfaces"]:
        occ = s.get("occupant") or {}
        for w in occ.get("forbidden") or []:
            for phrase in licensed:
                if _forbidden_matches(w, phrase):
                    hits.append({"branch": "M", "forbidding_surface": s["id"],
                                 "word": w, "phrase": phrase})
            if w.lower() in protected:
                hits.append({"branch": "D", "forbidding_surface": s["id"],
                             "word": w, "reason": protected[w.lower()]})
    return hits


def _unratified_ids(doc):
    return {s["id"] for s in doc["surfaces"] if is_unratified(s)}


def parse_scope(scope):
    """'subject' | 'view:ID' | 'stroke:ID' | ('view', id)."""
    if scope is None or scope == "subject":
        return ("subject", None)
    if isinstance(scope, tuple) and len(scope) == 2:
        kind, name = scope
        kind = str(kind).strip().lower()
        if kind in ("subject",):
            return ("subject", None)
        if kind in ("view", "views"):
            return ("view", None if name is None else str(name))
        if kind in ("stroke", "strokes"):
            return ("stroke", None if name is None else str(name))
        _andon("scope kind %r is not subject, view, or stroke" % (kind,))
    if isinstance(scope, str):
        raw = scope.strip()
        if raw == "subject":
            return ("subject", None)
        if ":" in raw:
            kind, name = raw.split(":", 1)
            return parse_scope((kind, name.strip()))
    _andon("scope %r is not subject, view:ID, or stroke:ID" % (scope,))


def scope_surface_ids(doc, scope="subject"):
    """Which surface ids the gate requires at this scope.

    subject -> None (all prompt surfaces). view/stroke -> the declared
    list. A missing declaration is no answer: refuse. Empty surfaces
    on a declared scope is no answer: refuse.
    """
    kind, name = parse_scope(scope)
    if kind == "subject":
        return None
    bucket_name = "views" if kind == "view" else "strokes"
    bucket = ((doc.get("scopes") or {}).get(bucket_name)) or {}
    if name not in bucket:
        _andon("no %s scope %s declared for %s"
               % (kind, name, doc.get("subject")))
    rec = bucket[name]
    ids = rec.get("surfaces")
    if not ids:
        _andon("scope %s:%s names no surfaces" % (kind, name))
    return set(ids)


def out_of_scope_hits(doc, prompt, scope_ids):
    """E64: at a declared view/stroke scope, an occupant phrase whose
    occupant owns NO surface inside scope_ids must be ABSENT from the
    prompt. subject scope (scope_ids is None) has nothing outside it by
    definition, so this always returns [] there - unaffected, exactly as
    every existing subject-scope caller already expects (require_canon's
    real spend sites - restylize_views.py, texpass_brush.py,
    brush_cloud_step.py - all gate at subject scope today; none of them
    pass scope="view:*"/"stroke:*" yet, so this function is dormant for
    every caller in the repo until one does).

    THE HOLE THIS CLOSES. Before this function, a declared scope could only
    REQUIRE in-scope phrases (scope_surface_ids + required_phrases). A
    prompt composed for the WRONG camera - E63's own confound, Arm P
    submitted at view='front' for yaw 135/225 - is a SUPERSET of what any
    narrower scope requires, so it satisfied that check trivially and would
    have passed check_prompt(doc, prompt, scope="view:3") even after
    scopes.views existed. This is the other half: presence of an
    out-of-scope occupant phrase is now itself a refusal.

    GENERIC, NOT FACE-SPECIFIC. Checked by surface membership only - this
    file names no "face" concept anywhere. canon/a1.surfaces.json's rear
    scopes (E64) exclude "eyes" and "mouth" (dropping N9/N10, the two
    charter-named face phrases this mechanism was built to catch) AND
    "face"/"neck" (dropping N6, "olive skin" - never named in the charter's
    can-fail list, but excluded from those scopes' surface lists all the
    same, and caught here for the same reason, by the same generic rule).
    style_face (a legal_clause, not a surface) has no surface id to be
    "outside" of and is therefore NOT covered by this function - see
    canon_compose.py's own module docstring for how its scope-conditioned
    inclusion is proven instead.

    An occupant sharing surfaces both inside and outside scope_ids (none on
    any canon file in this repo today - every named occupant's surface set
    sits wholly inside or wholly outside each declared view) is treated as
    IN scope: it is only "out of scope" if scope_ids excludes every surface
    it sits on.
    """
    if scope_ids is None:
        return []
    hits = []
    checked = set()
    for s in doc["surfaces"]:
        occ = s.get("occupant") or {}
        if occ.get("provenance") != "prompt":
            continue
        ph = occ.get("phrase")
        occ_id = occ.get("id")
        if not ph or not occ_id or occ_id in checked:
            continue
        sibling_ids = [s2["id"] for s2 in doc["surfaces"]
                       if (s2.get("occupant") or {}).get("id") == occ_id]
        if any(sid in scope_ids for sid in sibling_ids):
            continue
        checked.add(occ_id)
        if _present(ph, prompt):
            hits.append({"occupant": occ_id, "phrase": ph,
                        "surfaces": sibling_ids})
    return hits


def licensed_phrases(doc):
    """Spans the reverse check may remove from a prompt.

    Occupant phrases (any provenance), blocked additions, and declared
    legal_clauses. Not a model. Not a synonym table.
    """
    out = []
    for s in doc["surfaces"]:
        ph = (s.get("occupant") or {}).get("phrase")
        if ph and str(ph).strip():
            out.append(str(ph).strip())
    for b in doc.get("blocked_additions") or []:
        if b.get("phrase") and str(b["phrase"]).strip():
            out.append(str(b["phrase"]).strip())
    for c in doc.get("legal_clauses") or []:
        if c.get("phrase") and str(c["phrase"]).strip():
            out.append(str(c["phrase"]).strip())
    # JOINTS JOINED 2026-08-18 (E60 fold). A joint row already declares the
    # relationship between two surfaces ("plum vest edge against cream shirt"),
    # so its phrase is canon exactly as an occupant phrase is - it was simply
    # never licensed, which left a composer unable to state a layering the canon
    # already knew. Licensing is not requiring: a joint phrase MAY be emitted and
    # nothing refuses a prompt that omits it.
    for j in doc.get("joints") or []:
        if j.get("phrase") and str(j["phrase"]).strip():
            out.append(str(j["phrase"]).strip())
    return out


def required_legal_clauses(doc):
    """legal_clauses marked `required: true`. E59 Stage 0.

    Until now every legal_clause was licensed-but-optional: `licensed_phrases()`
    lets it occur without tripping the reverse/unlicensed check, but nothing
    required it to occur, so a staging clause (e.g. A1's `stage_head_forward`,
    "head facing straight ahead") could silently drop out of a prompt and the
    gate would stay quiet. That made a ratified staging clause decorative.

    Checked at EVERY scope, not filtered by scope_ids. A legal_clause names no
    surface id, so the surface-id narrowing that view/stroke scopes use has no
    honest way to exempt one — and the properties these clauses express
    ("the head stays forward") are meant to hold at every view, not just at
    subject scope. This is the strictest reading and the fail-closed one.

    Unmarked clauses (no `required` key, or `required: false`) are untouched:
    they keep exactly today's behaviour, licensed but optional. This list only
    grows when a clause's own author opts it in — it does not retroactively
    make every staging clause on every subject mandatory (W3 carries five
    unmarked legal_clauses; none of them enter this list).
    """
    out = []
    for c in doc.get("legal_clauses") or []:
        if c.get("required") is True:
            out.append(("clause:%s" % c["id"], c["phrase"]))
    return out


def unlicensed_residue(doc, prompt):
    """prompt minus licensed spans. Empty list if reverse is not armed.

    Reverse is armed iff the file declares `legal_clauses` (schema 2).
    Schema 1 stays one-directional: it cannot name the style class, so
    it cannot honestly ask prompt ⊆ canon.
    """
    if "legal_clauses" not in doc:
        return []
    if not isinstance(prompt, str):
        _andon("need a prompt")
    work = prompt.lower()
    phrases = sorted({p.lower() for p in licensed_phrases(doc) if p},
                     key=len, reverse=True)
    for ph in phrases:
        work = work.replace(ph, " ")
    work = re.sub(r"[^a-z0-9]+", " ", work)
    work = STOP.sub(" ", work)
    work = re.sub(r"\s+", " ", work).strip()
    if not work:
        return []
    return [{"span": work}]


def check_prompt(doc, prompt, scope="subject"):
    """Ratified phrases are required. Unratified phrases are reported.

    A drafted row (`ratify: true`) is not the Director's canon. Requiring
    it spends his credits on a phrase he has not seen. Omitting it from
    the report would hide the draft. Forbidden words still fire on every
    row, including drafts: adding a gauntlet is a spend in the wrong
    direction.

    Reverse (schema 2): a residue after licensed spans are removed is
    unlicensed and refuses. Same two verdicts as #17 — refuse or report.
    Unlicensed is a refuse. There is no warn.

    A `required: true` legal_clause (E59 Stage 0) is folded into the same
    `missing` list, checked at every scope regardless of scope_ids — it
    refuses exactly the way a missing ratified occupant phrase does, through
    the same list and the same ANDON message shape. Clauses carry no
    ratification flag (nothing in this schema drafts a legal_clause), so
    there is no unratified-clause path to mirror `unrat_missing`.

    E64: at a declared view/stroke scope, a phrase belonging to an occupant
    with no surface in scope_ids is a NEW refusal category, `out_of_scope`
    — see out_of_scope_hits()'s own docstring. subject scope is unaffected
    (scope_ids is None there, so this is always []).
    """
    if not isinstance(prompt, str):
        _andon("need a prompt")
    scope_ids = scope_surface_ids(doc, scope)
    unrat_ids = _unratified_ids(doc)
    missing = []
    unrat_missing = []
    req = 0
    for sid, ph in required_phrases(doc, scope_ids):
        raw_id = sid.split(":", 1)[-1] if sid.startswith("blocked:") else sid
        # blocked additions are author-time inventory, not drafts
        drafted = (raw_id in unrat_ids) and not sid.startswith("blocked:")
        if drafted:
            if not _present(ph, prompt):
                unrat_missing.append({"surface": sid, "phrase": ph})
            continue
        req += 1
        if not _present(ph, prompt):
            missing.append({"surface": sid, "phrase": ph})
    for cid, ph in required_legal_clauses(doc):
        req += 1
        if not _present(ph, prompt):
            missing.append({"surface": cid, "phrase": ph})
    forbidden = [{"surface": s, "word": w} for s, w in forbidden_hits(doc, prompt)]
    unlicensed = unlicensed_residue(doc, prompt)
    out_of_scope = out_of_scope_hits(doc, prompt, scope_ids)
    ok = (not missing) and (not forbidden) and (not unlicensed) and (not out_of_scope)
    kind, name = parse_scope(scope)
    return {
        "ok": ok,
        "missing": missing,
        "unratified_missing": unrat_missing,
        "forbidden": forbidden,
        "unlicensed": unlicensed,
        "out_of_scope": out_of_scope,
        "required": req,
        "scope": {"kind": kind, "id": name},
    }


def resolve_canon(path):
    if not path:
        return None
    if os.path.isfile(path):
        return os.path.abspath(path)
    alt = os.path.join(_REPO, path)
    if os.path.isfile(alt):
        return os.path.abspath(alt)
    _andon("no canon %s" % path)


def resolve_subject(subject, search_path=None):
    """subject id -> surfaces file. Census first, then the search path.

    A subject with an IDENTITY.md and no surfaces file is a named
    refusal, not an unknown-subject error. That is the design: four
    subjects stay undone until a human walks them.
    """
    if not subject or not str(subject).strip():
        _andon("need a subject")
    key = str(subject).strip()
    ident_rel = None
    surf_rel = None
    for sub, ident, surf, _prof in CENSUS_ROWS:
        if sub.lower() == key.lower():
            ident_rel, surf_rel = ident, surf
            break
    if surf_rel:
        path = os.path.join(_REPO, surf_rel.replace("/", os.sep))
        if os.path.isfile(path):
            return os.path.abspath(path)
        _andon("no canon for subject %s (surfaces path %s missing)"
               % (key, surf_rel))
    roots = list(search_path) if search_path is not None else list(SEARCH_PATH)
    names = (key + ".surfaces.json",
             key.lower() + ".surfaces.json",
             key.upper() + ".surfaces.json")
    for root in roots:
        for name in names:
            p = os.path.join(root, name)
            if os.path.isfile(p):
                return os.path.abspath(p)
    if ident_rel:
        _andon("no canon for subject %s (identity exists, surfaces missing)"
               % key)
    _andon("unknown subject %s" % key)


def cover(doc, prompt, scope="subject"):
    """The router question: at this scope, is this prompt covered?"""
    chk = check_prompt(doc, prompt, scope=scope)
    cov = coverage(doc)
    return {"check": chk, "coverage": cov}


def ask(subject, prompt, scope="subject", search_path=None):
    """Resolve + load + cover. Refuses when there is no canon at all."""
    path = resolve_subject(subject, search_path=search_path)
    doc = load_canon(path)
    out = cover(doc, prompt, scope=scope)
    out["path"] = path
    return out


def refuse_uncovered(canon_path, prompt, scope="subject"):
    """The path gate. Import this; do not re-roll the check at each caller."""
    path = resolve_canon(canon_path)
    doc = load_canon(path)
    chk = check_prompt(doc, prompt, scope=scope)
    cov = coverage(doc)
    if not chk["ok"]:
        _andon(
            "canon does not cover ratified prompt: missing=%s forbidden=%s "
            "unlicensed=%s out_of_scope=%s; unratified named not required: %s"
            % (chk["missing"], chk["forbidden"], chk.get("unlicensed") or [],
               chk.get("out_of_scope") or [], cov["unratified_ids"]))
    return chk, cov


def subject_status(subject):
    """Census lookup that does not raise. Used by require_canon.

    surfaces       - IDENTITY + a surfaces file that loads
    identity-only  - IDENTITY, no surfaces (GALLEON/DRAGON/LOGO/E10-LAYER)
    unknown        - not in the census
    """
    if not subject or not str(subject).strip():
        return {"status": "unknown", "subject": None, "path": None,
                "identity": None}
    key = str(subject).strip()
    for sub, ident, surf, _prof in CENSUS_ROWS:
        if sub.lower() != key.lower():
            continue
        if surf:
            path = os.path.join(_REPO, surf.replace("/", os.sep))
            if os.path.isfile(path):
                return {"status": "surfaces", "subject": sub, "path": path,
                        "identity": ident}
            return {"status": "identity-only", "subject": sub, "path": None,
                    "identity": ident}
        return {"status": "identity-only", "subject": sub, "path": None,
                "identity": ident}
    return {"status": "unknown", "subject": key, "path": None, "identity": None}


def infer_subject_from_profile(profile_path):
    """Match a profile path to a CENSUS_ROWS subject. None if not listed."""
    if not profile_path:
        return None
    try:
        have = os.path.normcase(os.path.abspath(profile_path))
    except (TypeError, ValueError, OSError):
        return None
    for sub, _ident, _surf, prof_rel in CENSUS_ROWS:
        if not prof_rel:
            continue
        want = os.path.normcase(os.path.abspath(
            os.path.join(_REPO, prof_rel.replace("/", os.sep))))
        if have == want:
            return sub
    return None


def report_replay_drift(doc, prompt, scope="subject"):
    """Replay verdict. Reports; never refuses on missing/unlicensed/forbidden.

    A recorded prompt is a historical object. The canon moving under it
    (t87: ARMB 16/17 -> 14/19) is drift to name, not a reason to halt a
    faithful replay. refuses is always False. That is not a warn checkbox:
    the record is mandatory and a test pins that a covering-fail still
    returns replay_drift rather than ok-and-silent.
    """
    chk = check_prompt(doc, prompt, scope=scope)
    return {
        "verdict": "replay_match" if chk["ok"] else "replay_drift",
        "check": chk,
        "refuses": False,
    }


def require_canon(prompt, canon_path=None, subject=None, no_canon=False,
                  profile_path=None, scope="subject"):
    """Fail-closed spend gate. Silence is dead.

    --no-canon is the named escape, and only for a census identity-only
    subject. Combining it with a surfaces path, or aiming it at W3, is
    a refuse. That is the checkbox trap.
    """
    if prompt is None:
        _andon("need a prompt")
    path = (str(canon_path).strip() if canon_path else None) or None
    subj = (str(subject).strip() if subject else None) or None
    if not subj:
        subj = infer_subject_from_profile(profile_path)
    if no_canon and path:
        _andon("no-canon refused: surfaces attached at %s" % path)
    if path:
        chk, cov = refuse_uncovered(path, prompt, scope=scope)
        return {"gated": True, "subject": subj, "path": path,
                "check": chk, "coverage": cov, "note": None}
    if subj:
        st = subject_status(subj)
        if st["status"] == "surfaces":
            if no_canon:
                _andon(
                    "no-canon refused: %s has surfaces at %s"
                    % (st["subject"], st["path"]))
            chk, cov = refuse_uncovered(st["path"], prompt, scope=scope)
            return {"gated": True, "subject": st["subject"], "path": st["path"],
                    "check": chk, "coverage": cov, "note": None}
        if st["status"] == "identity-only":
            if not no_canon:
                _andon(
                    "no canon for subject %s (identity exists, surfaces "
                    "missing); pass --no-canon to proceed ungated"
                    % st["subject"])
            note = ("%s identity exists, surfaces missing"
                    % st["subject"])
            return {"gated": False, "subject": st["subject"], "path": None,
                    "check": None, "coverage": None, "note": note}
        _andon("unknown subject %s" % subj)
    if no_canon:
        _andon("no-canon requires a census subject")
    _andon(
        "no canon: pass --canon PATH, or --subject NAME, or "
        "--no-canon --subject NAME for an identity-only subject")


def occupancy(doc):
    """One prompt occupant per surface. Blocked additions stay blocked."""
    collisions = []
    by_id = {s["id"]: s for s in doc["surfaces"]}
    for b in doc.get("blocked_additions") or []:
        onto = b.get("onto")
        if onto not in by_id:
            _andon("blocked addition %s names unknown surface %s" % (
                b.get("id"), onto))
        occ = by_id[onto].get("occupant")
        if occ and occ.get("provenance") == "prompt" and occ.get("phrase"):
            # this is the predicted-drop class, recorded on purpose
            collisions.append({
                "addition": b.get("id"),
                "onto": onto,
                "occupant": occ.get("id"),
                "disposition": "blocked",
            })
    # two surfaces may share a phrase (paired pauldrons); two occupants
    # on ONE surface cannot be expressed in this schema. The check is:
    # occupant is a single object or null. Already enforced at load.
    return {"ok": True, "blocked": collisions}


def parse_named_table(text):
    """IDENTITY NAMED-table rows: id + phrase (markdown bold stripped)."""
    rows = []
    in_named = False
    for ln in text.splitlines():
        if ln.startswith("## NAMED"):
            in_named = True
            continue
        if in_named and ln.startswith("## "):
            break
        if not in_named:
            continue
        m = NAMED_ROW.match(ln)
        if not m:
            continue
        nid, raw = m.group(1), m.group(2)
        phrase = re.sub(r"\*\*", "", raw).strip()
        if nid and phrase:
            rows.append((nid, phrase))
    return rows


def pin_identity(doc, identity_path):
    if not os.path.isfile(identity_path):
        _andon("no identity %s" % identity_path)
    with open(identity_path, encoding="utf-8") as _fh:
        text = _fh.read()
    named = parse_named_table(text)
    if not named:
        _andon("no NAMED rows in %s" % identity_path)
    json_phrases = {}
    for s in doc["surfaces"]:
        occ = s.get("occupant") or {}
        if occ.get("id") and occ.get("phrase"):
            json_phrases[occ["id"]] = occ["phrase"]
    for b in doc.get("blocked_additions") or []:
        if b.get("id") and b.get("phrase"):
            json_phrases[b["id"]] = b["phrase"]
    missing_in_json = []
    for nid, phrase in named:
        if nid not in json_phrases:
            missing_in_json.append(nid)
        elif json_phrases[nid] != phrase:
            missing_in_json.append("%s phrase %r != %r" % (
                nid, json_phrases[nid], phrase))
    extra = []
    named_ids = {n for n, _ in named}
    for nid in json_phrases:
        if re.match(r"^[A-Z]\d+$", nid) and nid not in named_ids:
            extra.append(nid)
    if missing_in_json or extra:
        _andon(
            "identity pin failed: missing_in_json=%s extra_named_ids=%s"
            % (missing_in_json, extra))
    return {"ok": True, "named_rows": len(named), "json_phrases": len(json_phrases)}


def sidecar_path(canon_path):
    if canon_path.endswith(".surfaces.json"):
        return canon_path[: -len(".surfaces.json")] + ".verify.json"
    return os.path.splitext(canon_path)[0] + ".verify.json"


def load_sidecar(canon_path):
    side = sidecar_path(canon_path)
    if not os.path.isfile(side):
        return None, side
    return json.load(open(side, encoding="utf-8")), side


def verify_regions(twin_rgb, ref_rgb, regions, mask=None):
    """Per-region median CIE76 dE. Writes state; does not edit the canon."""
    if twin_rgb.shape != ref_rgb.shape:
        _andon("twin %s vs reference %s" % (twin_rgb.shape, ref_rgb.shape))
    H, W = twin_rgb.shape[:2]
    t01 = twin_rgb.astype(np.float64) / 255.0
    r01 = ref_rgb.astype(np.float64) / 255.0
    dE = np.linalg.norm(to_lab(t01) - to_lab(r01), axis=-1)
    if mask is None:
        mask = np.ones((H, W), dtype=bool)
    out = []
    for reg in regions:
        name = reg["name"]
        x0, y0, x1, y1 = [int(v) for v in reg["box"]]
        if x0 < 0 or y0 < 0 or x1 > W or y1 > H or x1 <= x0 or y1 <= y0:
            _andon("region %s box %s exceeds %dx%d" % (name, [x0, y0, x1, y1], W, H))
        sel = np.zeros((H, W), dtype=bool)
        sel[y0:y1, x0:x1] = True
        sel &= mask
        if not sel.any():
            out.append({"name": name, "px": 0, "state": "empty"})
            continue
        med = float(np.median(dE[sel]))
        if med <= DE_LANDED:
            state = "landed"
        elif med > DE_MISSED:
            state = "missed"
        else:
            state = "uncertain"
        out.append({
            "name": name,
            "px": int(sel.sum()),
            "median_dE": med,
            "state": state,
        })
    return out


def phrase_hits_in_text(text, phrases):
    hit = []
    miss = []
    for nid, ph in phrases:
        key = ARTICLE.sub("", ph.strip()).lower()
        if key and key in text.lower():
            hit.append(nid)
        else:
            miss.append(nid)
    return hit, miss


def w3_named_phrases():
    path = os.path.join(_REPO, "canon", "W3-IDENTITY.md")
    with open(path, encoding="utf-8") as _fh:
        text = _fh.read()
    return parse_named_table(text)


def profile_default_prompt():
    path = os.path.join(_REPO, "profiles", "character.json")
    with open(path, encoding="utf-8") as _fh:
        doc = json.load(_fh)
    return doc["tools"]["restylize_views.py"]["prompt"]["value"]


# Identity files and the surfaces / profile they pair with, when they do.
# LOGO has no NAMED table. E10-LAYER is a layer identity, not a twin subject.
# Generating missing surfaces files is not this build.
CENSUS_ROWS = (
    ("W3", "canon/W3-IDENTITY.md", "canon/w3.surfaces.json",
     "profiles/character.json"),
    ("GALLEON", "canon/GALLEON-IDENTITY.md", None, "profiles/ship.json"),
    ("DRAGON", "canon/DRAGON-IDENTITY.md", None, "profiles/beast.json"),
    ("LONGSWORD", "canon/LONGSWORD-IDENTITY.md",
     "canon/longsword.surfaces.json", "profiles/prop.json"),
    ("E10-LAYER", "canon/E10-LAYER-IDENTITY.md", None, None),
    ("LOGO", "canon/LOGO-IDENTITY.md", None, None),
    # A1 - the reference-first exemplar (E57 2026-08-17; profiled E58 2026-08-18).
    # profiles/a1.json is A1's OWN profile, authored at E58 Stage D from the ratified
    # canon directly (not relocated from an accepted asset - A1 has none yet). The
    # placeholder pairing to W3's profiles/character.json (E57) is retired here.
    ("A1", "canon/A1-IDENTITY.md", "canon/a1.surfaces.json",
     "profiles/a1.json"),
)


def _profile_restylize_prompt(rel):
    path = os.path.join(_REPO, rel.replace("/", os.sep))
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as _fh:
        doc = json.load(_fh)
    block = (doc.get("tools") or {}).get("restylize_views.py") or {}
    ent = block.get("prompt") or {}
    return ent.get("value")


def census():
    """One row per IDENTITY.md. Quoteable. Does not invent surfaces files."""
    rows = []
    for subject, ident_rel, surf_rel, prof_rel in CENSUS_ROWS:
        ident_path = os.path.join(_REPO, ident_rel.replace("/", os.sep))
        named = []
        if os.path.isfile(ident_path):
            with open(ident_path, encoding="utf-8") as _fh:
                named = parse_named_table(_fh.read())
        rec = {
            "subject": subject,
            "identity": ident_rel,
            "identity_named": len(named),
            "surfaces": surf_rel,
            "occupancy": None,
            "ratified": None,
            "unratified": None,
            "profile": prof_rel,
            "profile_hits": None,
            "profile_named": len(named) if named else None,
        }
        if surf_rel:
            doc = load_canon(os.path.join(_REPO, surf_rel.replace("/", os.sep)))
            cov = coverage(doc)
            rec["occupancy"] = "%d/%d" % (cov["named"], cov["prompt_surfaces"])
            rec["ratified"] = "%d/%d" % (cov["ratified"], cov["prompt_surfaces"])
            rec["unratified"] = cov["unratified"]
            rec["unratified_ids"] = cov["unratified_ids"]
        if prof_rel and named:
            prompt = _profile_restylize_prompt(prof_rel)
            if prompt is not None:
                hit, _miss = phrase_hits_in_text(prompt, named)
                rec["profile_hits"] = len(hit)
        rec["bind"] = None
        if surf_rel:
            rec["bind"] = _bind_census_cell(surf_rel)
        rows.append(rec)
    return rows


def _bind_census_cell(surf_rel):
    """Sibling .binding.json coverage, or NONE. Faces, not pixels."""
    import canon_bind as B
    path = os.path.join(_REPO, surf_rel.replace("/", os.sep))
    bpath = B.binding_path(path)
    if not os.path.isfile(bpath):
        return "NONE"
    try:
        surf = load_canon(path)
        bind = B.load_binding(bpath, surf)
        cov = B.coverage(bind)
    except Exception as e:
        return "ANDON %s" % e
    return "%d/%d faces, %d proposed" % (
        cov["bound"], cov["surfaces"], cov["proposed"])


def format_census(rows):
    lines = [
        "canon_gate %s  census  (occupancy is not ratification)"
        % TOOL_VERSION,
        "%-10s %7s %11s %10s %10s %s"
        % ("subject", "named", "occupancy", "ratified", "prof_hit", "surfaces"),
    ]
    for r in rows:
        lines.append(
            "%-10s %7d %11s %10s %10s %s"
            % (r["subject"], r["identity_named"],
               r["occupancy"] or "-",
               r["ratified"] or "-",
               ("-" if r["profile_hits"] is None
                else "%d/%d" % (r["profile_hits"], r["profile_named"])),
               r["surfaces"] or "NONE"))
    lines.append("bind (faces; 0.00 is unbound; names live on the surfaces file)")
    for r in rows:
        lines.append("  %-10s %s" % (r["subject"], r.get("bind") or "NONE"))
    return "\n".join(lines) + "\n"


def _selftest_calibration():
    named = w3_named_phrases()
    if len(named) != W3_NAMED:
        _andon("W3 NAMED rows are %d, not %d" % (len(named), W3_NAMED))
    prompt = profile_default_prompt()
    hit, miss = phrase_hits_in_text(prompt, named)
    if len(hit) != PROFILE_DEFAULT_HITS:
        _andon(
            "profile default hits %d of %d, not %d (hit=%s miss=%s)"
            % (len(hit), W3_NAMED, PROFILE_DEFAULT_HITS, hit, miss))
    return hit, miss


def _selftest_gates(scratch):
    fixture = {
        "subject": "FIXT",
        "kind": "prop",
        "schema": 1,
        "surfaces": [
            {"id": "blade", "occupant": {
                "id": "P1", "phrase": "a steel blade", "provenance": "prompt"}},
            {"id": "grip", "occupant": {
                "id": "P2", "phrase": "a leather grip", "provenance": "prompt"}},
            {"id": "pommel", "occupant": None},
            {"id": "sil", "occupant": {
                "id": "M1", "phrase": None, "provenance": "mesh"}},
            {"id": "arm", "occupant": {
                "id": "bare", "phrase": None, "provenance": "prompt",
                "kind": "bare", "forbidden": ["sleeve"]}},
        ],
        "blocked_additions": [
            {"id": "P9", "phrase": "gold inlay on the blade", "onto": "blade"},
        ],
        "joints": [{"id": "j1", "a": "blade", "b": "grip", "phrase": "cut"}],
    }
    path = os.path.join(scratch, "fixt.surfaces.json")
    with open(path, "w", encoding="utf-8") as _fh:
        json.dump(fixture, _fh)
    doc = load_canon(path)
    cov = coverage(doc)
    # prompt surfaces: blade, grip, pommel (hole), arm (bare) = 4
    # named: blade, grip, arm = 3; coverage 0.75
    if cov["prompt_surfaces"] != 4 or cov["named"] != 3:
        _andon("fixture coverage counts %s" % cov)
    if abs(cov["coverage"] - 0.75) > 1e-12:
        _andon("fixture coverage is %r, not 0.75" % cov["coverage"])
    good = "a steel blade, a leather grip, gold inlay on the blade"
    chk = check_prompt(doc, good)
    if not chk["ok"]:
        _andon("complete fixture prompt refused: %s" % chk)
    thin = "a steel blade"
    chk2 = check_prompt(doc, thin)
    if chk2["ok"] or not any(m["phrase"] == "a leather grip" for m in chk2["missing"]):
        _andon("thin prompt did not fail on leather grip")
    neg = "a steel blade, no a leather grip, gold inlay on the blade"
    chk3 = check_prompt(doc, neg)
    if chk3["ok"]:
        _andon("negated leather grip passed")
    sleeve = good + ", a long sleeve"
    chk4 = check_prompt(doc, sleeve)
    if chk4["ok"] or not chk4["forbidden"]:
        _andon("sleeve on a bare arm did not fire")
    sless = good + ", sleeveless"
    chk5 = check_prompt(doc, sless)
    if not chk5["ok"]:
        _andon("sleeveless was treated as a sleeve: %s" % chk5)
    # schema 1: reverse is not armed
    if chk.get("unlicensed"):
        _andon("schema-1 fixture armed reverse: %s" % chk)
    occ = occupancy(doc)
    if not occ["blocked"] or occ["blocked"][0]["addition"] != "P9":
        _andon("blocked addition was not reported")
    # verify: identical images land; a recolour misses
    a = np.full((16, 16, 3), 40, dtype=np.uint8)
    b = a.copy()
    b[:, 8:] = (200, 20, 20)
    regs = [{"name": "left", "box": [0, 0, 8, 16]},
            {"name": "right", "box": [8, 0, 16, 16]}]
    same = verify_regions(a, a, regs)
    if same[0]["state"] != "landed" or same[1]["state"] != "landed":
        _andon("identical images did not land: %s" % same)
    diff = verify_regions(b, a, regs)
    if diff[0]["state"] != "landed":
        _andon("unchanged half did not land: %s" % diff)
    if diff[1]["state"] != "missed":
        _andon("recoloured half was not missed: %s" % diff)
    _selftest_router(scratch)
    return cov


def _selftest_router(scratch):
    """Schema 2: both directions, scope, resolve, stale consumer."""
    fixture = {
        "subject": "R2",
        "kind": "prop",
        "schema": 2,
        "legal_clauses": [
            {"id": "bg", "phrase": "plain grey background", "class": "style"},
        ],
        "scopes": {
            "views": {
                "0": {"surfaces": ["blade", "grip"], "status": "draft"},
            },
            "strokes": {},
        },
        "surfaces": [
            {"id": "blade", "occupant": {
                "id": "P1", "phrase": "a steel blade", "provenance": "prompt"}},
            {"id": "grip", "occupant": {
                "id": "P2", "phrase": "a leather grip", "provenance": "prompt"}},
            {"id": "pommel", "occupant": {
                "id": "P3", "phrase": "a gold pommel", "provenance": "prompt"}},
        ],
        "blocked_additions": [],
        "joints": [],
    }
    path = os.path.join(scratch, "r2.surfaces.json")
    with open(path, "w", encoding="utf-8") as _fh:
        json.dump(fixture, _fh)
    doc = load_canon(path)
    covering = "a steel blade, a leather grip, a gold pommel, plain grey background"
    chk = check_prompt(doc, covering)
    if not chk["ok"]:
        _andon("schema-2 covering prompt refused: %s" % chk)
    neck = covering + ", gold necklace"
    chk_n = check_prompt(doc, neck)
    if chk_n["ok"]:
        _andon("gold necklace passed the reverse check")
    if not any("gold necklace" in (u.get("span") or "") for u in chk_n["unlicensed"]):
        _andon("unlicensed residue missed gold necklace: %s" % chk_n)
    view0 = check_prompt(doc, "a steel blade, a leather grip, plain grey background",
                         scope="view:0")
    if not view0["ok"]:
        _andon("view:0 covering prompt refused: %s" % view0)
    view0_thin = check_prompt(doc, "a steel blade, plain grey background",
                              scope="view:0")
    if view0_thin["ok"] or not any(m["phrase"] == "a leather grip"
                                   for m in view0_thin["missing"]):
        _andon("view:0 did not require the in-scope grip")
    try:
        check_prompt(doc, covering, scope="view:9")
        _andon("undeclared view:9 did not refuse")
    except Andon as e:
        if "no view scope 9" not in str(e):
            _andon("view:9 refused for the wrong reason: %s" % e)
    try:
        check_prompt(doc, covering, scope="stroke:k")
        _andon("undeclared stroke did not refuse")
    except Andon as e:
        if "no stroke scope k" not in str(e):
            _andon("stroke refused for the wrong reason: %s" % e)
    stale = dict(fixture)
    stale["schema"] = 3
    stale_path = os.path.join(scratch, "stale.surfaces.json")
    with open(stale_path, "w", encoding="utf-8") as _fh:
        json.dump(stale, _fh)
    try:
        load_canon(stale_path)
        _andon("schema 3 loaded on a schema-2 consumer")
    except Andon as e:
        if "stale consumer" not in str(e):
            _andon("schema 3 refused for the wrong reason: %s" % e)
    try:
        resolve_subject("GALLEON")
        _andon("GALLEON resolved to a surfaces file")
    except Andon as e:
        if "identity exists, surfaces missing" not in str(e):
            _andon("GALLEON refused for the wrong reason: %s" % e)
    w3 = resolve_subject("W3")
    if not os.path.isfile(w3):
        _andon("W3 did not resolve")
    # fail-closed
    try:
        require_canon("anything")
        _andon("silence did not refuse")
    except Andon as e:
        if "no canon:" not in str(e):
            _andon("silence refused for the wrong reason: %s" % e)
    try:
        require_canon("anything", no_canon=True, subject="W3")
        _andon("no-canon on W3 did not refuse")
    except Andon as e:
        if "no-canon refused" not in str(e):
            _andon("no-canon W3 refused for the wrong reason: %s" % e)
    ung = require_canon("anything", no_canon=True, subject="GALLEON")
    if ung["gated"] or "GALLEON" not in (ung.get("note") or ""):
        _andon("GALLEON --no-canon was not ungated: %s" % ung)
    drift = report_replay_drift(load_canon(w3), "plain grey background")
    if drift["refuses"] or drift["verdict"] != "replay_drift":
        _andon("replay_drift refused or misnamed: %s" % drift)
    _selftest_required_clause(scratch)


def _selftest_required_clause(scratch):
    """E59 Stage 0: legal_clause required:true must occur; unmarked must not.

    Two can-fail checks, named separately in the charter so neither one alone
    proves the change did what it says: (a) stripping the required clause
    refuses, naming it, same shape as a missing ratified occupant phrase;
    (b) stripping an UNMARKED clause does NOT refuse — without this half a
    change that made every legal_clause mandatory by accident would pass (a)
    and go unnoticed, on this fixture and on W3's five unmarked clauses alike.
    """
    fixture = {
        "subject": "R3",
        "kind": "prop",
        "schema": 2,
        "legal_clauses": [
            {"id": "bg", "phrase": "plain grey background", "class": "style"},
            {"id": "pose", "phrase": "head facing straight ahead",
             "class": "staging", "required": True},
        ],
        "surfaces": [
            {"id": "blade", "occupant": {
                "id": "P1", "phrase": "a steel blade", "provenance": "prompt"}},
        ],
        "blocked_additions": [],
        "joints": [],
    }
    path = os.path.join(scratch, "r3.surfaces.json")
    with open(path, "w", encoding="utf-8") as _fh:
        json.dump(fixture, _fh)
    doc = load_canon(path)
    full = "a steel blade, plain grey background, head facing straight ahead"
    chk_full = check_prompt(doc, full)
    if not chk_full["ok"]:
        _andon("required-clause fixture: full prompt refused: %s" % chk_full)
    # (a) the required clause, stripped -> refuses, naming it
    stripped_required = "a steel blade, plain grey background"
    chk_req = check_prompt(doc, stripped_required)
    if chk_req["ok"] or not any(
            m["phrase"] == "head facing straight ahead" for m in chk_req["missing"]):
        _andon("required-clause fixture: missing required clause did not "
               "refuse naming it: %s" % chk_req)
    # (b) the UNMARKED clause ("bg"), stripped -> still ok. This is the half
    # that proves the change did not make every staging clause mandatory.
    stripped_unmarked = "a steel blade, head facing straight ahead"
    chk_unmarked = check_prompt(doc, stripped_unmarked)
    if not chk_unmarked["ok"]:
        _andon("required-clause fixture: an UNMARKED clause's absence wrongly "
               "refused (every staging clause would be mandatory): %s"
               % chk_unmarked)
    # a malformed `required` value is a load failure, not a silent default
    bad = dict(fixture)
    bad["legal_clauses"] = [dict(fixture["legal_clauses"][0]),
                            {"id": "pose", "phrase": "x", "class": "staging",
                             "required": "yes"}]
    bad_path = os.path.join(scratch, "r3bad.surfaces.json")
    with open(bad_path, "w", encoding="utf-8") as _fh:
        json.dump(bad, _fh)
    try:
        load_canon(bad_path)
        _andon("required: \"yes\" (a string, not a bool) loaded without refusing")
    except Andon as e:
        if "required must be a bool" not in str(e):
            _andon("malformed required refused for the wrong reason: %s" % e)


def _selftest_collision(scratch):
    """E62 fence 2 - both branches, each proven by a can-fail leg.

    (a) W3 - the NAMED FIXTURE the charter requires stay green, run against
        the REAL file (not a copy): Branch M's matcher fires on nothing
        among W3's licensed phrases, because the only candidate containing
        'sleeve' is "a dark green knitted sleeveless tunic" and the
        lookahead exempts it. The two real forbidden:["sleeve"] rows
        (upper_arm_L/R) therefore do not collide.

    (b) A SYNTHETIC subject whose licensed phrase carries a TRUE (unguarded)
        sleeve token, plus forbidden:["sleeve"] declared elsewhere - the
        positive case W3 is deliberately built NOT to exercise. Must refuse
        under Branch M. A negative control (the same fixture with the
        forbidden list emptied) must load clean, proving the refusal was
        about the collision and not some other defect in the fixture.

    (c) A1 - Branch D. First reconfirms the advisor's own spec-correction-
        time measurement: Branch M alone does not cover A1 (no licensed
        phrase of A1's contains an unguarded 'sleeve'). Then a COPY of A1's
        real doc, with forbidden:["sleeve"] injected onto shirt_collar,
        must refuse under Branch D (the protected_tokens declaration this
        arc adds to the real file). Finally the SAME injected copy with
        protected_tokens removed must load CLEAN - the charter's own
        required proof that the protection lives in the DATA, not in a
        comment: strip the declaration and the identical mutation slips
        through both branches.
    """
    # (a) W3 - real file, must stay green after the patch
    w3_doc = load_canon(resolve_subject("W3"))
    w3_hits = collision_hits(w3_doc)
    if w3_hits:
        _andon("W3's real canon collides after the E62 patch - the named "
               "fixture (sleeve on a bare arm / sleeveless tunic) broke: %s"
               % w3_hits)

    # (b) synthetic subject - Branch M positive case
    synth = {
        "subject": "COLFIX", "kind": "prop", "schema": 1,
        "surfaces": [
            {"id": "torso", "occupant": {
                "id": "P1", "phrase": "a linen shirt with a rolled sleeve",
                "provenance": "prompt"}},
            {"id": "arm", "occupant": {
                "id": "bare", "phrase": None, "provenance": "prompt",
                "kind": "bare", "forbidden": ["sleeve"]}},
        ],
    }
    synth_path = os.path.join(scratch, "colfix.surfaces.json")
    with open(synth_path, "w", encoding="utf-8") as _fh:
        json.dump(synth, _fh)
    try:
        load_canon(synth_path)
        _andon("synthetic subject with a true sleeve token in a licensed "
               "phrase + forbidden:['sleeve'] did NOT refuse under Branch M")
    except Andon as e:
        if "collides" not in str(e):
            _andon("synthetic Branch M subject refused for the wrong "
                   "reason: %s" % e)
    synth_clean = json.loads(json.dumps(synth))
    synth_clean["surfaces"][1]["occupant"]["forbidden"] = []
    clean_path = os.path.join(scratch, "colfix_clean.surfaces.json")
    with open(clean_path, "w", encoding="utf-8") as _fh:
        json.dump(synth_clean, _fh)
    load_canon(clean_path)  # must NOT raise - proves the refusal above was real

    # (c) A1 - Branch D
    a1_path = resolve_subject("A1")
    with open(a1_path, encoding="utf-8") as _fh:
        a1_doc_raw = json.load(_fh)
    if "sleeve" not in (a1_doc_raw.get("protected_tokens") or {}):
        _andon("canon/a1.surfaces.json is missing the E62 protected_tokens "
               "'sleeve' declaration this leg depends on")
    lic = licensed_phrases(load_canon(a1_path))
    if any(_forbidden_matches("sleeve", p) for p in lic):
        _andon("A1's licensed phrases now contain an unguarded 'sleeve' "
               "token - Branch M would already cover this case and the "
               "Branch D can-fail leg below would prove nothing")

    injected = json.loads(json.dumps(a1_doc_raw))
    found_shirt = False
    for s in injected["surfaces"]:
        if s["id"] == "shirt_collar":
            occ = s["occupant"]
            occ["forbidden"] = list(occ.get("forbidden") or []) + ["sleeve"]
            found_shirt = True
    if not found_shirt:
        _andon("A1 fixture: shirt_collar surface not found to inject onto")
    inj_path = os.path.join(scratch, "a1_injected.surfaces.json")
    with open(inj_path, "w", encoding="utf-8") as _fh:
        json.dump(injected, _fh)
    try:
        load_canon(inj_path)
        _andon("A1 + forbidden:['sleeve'] on shirt_collar did NOT refuse - "
               "Branch D is not enforcing the protected_tokens declaration")
    except Andon as e:
        if "collides" not in str(e):
            _andon("A1 Branch D injection refused for the wrong reason: %s" % e)

    # the can-fail proof itself: SAME injected mutation, declaration removed
    # -> must load CLEAN. This is what proves the protection lives in the
    # data rather than in a comment.
    injected_no_decl = json.loads(json.dumps(injected))
    injected_no_decl.pop("protected_tokens", None)
    no_decl_path = os.path.join(scratch, "a1_injected_no_decl.surfaces.json")
    with open(no_decl_path, "w", encoding="utf-8") as _fh:
        json.dump(injected_no_decl, _fh)
    load_canon(no_decl_path)  # must NOT raise


def _selftest_out_of_scope(scratch):
    """E64 fence 2 - a phrase belonging to a surface OUTSIDE a declared
    view/stroke scope is a refusal if present, checked generically by
    surface membership (no face-specific vocabulary here - see
    out_of_scope_hits()'s own docstring; canon_compose.py's selftest proves
    the same property on A1's real data, plus the reversion proof against
    E63's actual confound).

    Four can-fail legs, because a boundary this shape can be wrong four
    ways: (a) an in-scope phrase, present, is fine - the new check must not
    fire on correct work; (b) an out-of-scope phrase, present, refuses,
    NAMING it - the positive case this function exists for; (c) subject
    scope is UNAFFECTED - the identical bytes that refuse at view:0 (where
    "grip" is excluded) must pass at subject scope (where "grip" is simply
    a required surface, not an excluded one) - proves scope_ids=None truly
    short-circuits rather than merely producing an empty list by accident;
    (d) fence 1 - a scopes.views entry naming an unknown surface id refuses
    AT LOAD TIME, the exact mechanism that would have caught a typo in this
    arc's own eight hand-written lists before any of them reached a gate
    call.
    """
    fixture = {
        "subject": "OOS", "kind": "prop", "schema": 2,
        "legal_clauses": [],
        "scopes": {
            "views": {"0": {"surfaces": ["blade"], "status": "draft"}},
            "strokes": {},
        },
        "surfaces": [
            {"id": "blade", "occupant": {
                "id": "P1", "phrase": "a steel blade", "provenance": "prompt"}},
            {"id": "grip", "occupant": {
                "id": "P2", "phrase": "a leather grip", "provenance": "prompt"}},
        ],
        "blocked_additions": [],
        "joints": [],
    }
    path = os.path.join(scratch, "oos.surfaces.json")
    with open(path, "w", encoding="utf-8") as _fh:
        json.dump(fixture, _fh)
    doc = load_canon(path)

    # (a) an in-scope phrase, present, is fine
    in_scope_ok = check_prompt(doc, "a steel blade", scope="view:0")
    if not in_scope_ok["ok"] or in_scope_ok["out_of_scope"]:
        _andon("in-scope-only prompt was flagged out_of_scope: %s" % in_scope_ok)

    # (b) the CONTAINS-refuses direction, named
    with_grip = check_prompt(doc, "a steel blade, a leather grip", scope="view:0")
    if with_grip["ok"]:
        _andon("out-of-scope 'a leather grip' at view:0 did not refuse")
    if not any(h["phrase"] == "a leather grip" for h in with_grip["out_of_scope"]):
        _andon("out_of_scope did not name the offending phrase: %s" % with_grip)

    # (c) subject scope unaffected by the identical bytes
    subj = check_prompt(doc, "a steel blade, a leather grip")
    if not subj["ok"] or subj["out_of_scope"]:
        _andon("subject scope was affected by out_of_scope logic: %s" % subj)

    # (d) fence 1 - an unresolvable scope list entry refuses at load time
    bad = json.loads(json.dumps(fixture))
    bad["scopes"]["views"]["0"]["surfaces"] = ["blade", "no-such-surface"]
    bad_path = os.path.join(scratch, "oos_bad.surfaces.json")
    with open(bad_path, "w", encoding="utf-8") as _fh:
        json.dump(bad, _fh)
    try:
        load_canon(bad_path)
        _andon("a scopes.views entry naming an unknown surface id did not "
               "refuse at load time")
    except Andon as e:
        if "names unknown surface" not in str(e):
            _andon("unknown-surface scope entry refused for the wrong "
                   "reason: %s" % e)


def selftest(scratch=None):
    _selftest_calibration()
    if scratch is None:
        scratch = tempfile.mkdtemp(prefix="canon_gate_")
    result = _selftest_gates(scratch)
    _selftest_collision(scratch)
    _selftest_out_of_scope(scratch)
    return result


def build_parser():
    p = argparse.ArgumentParser(
        description="Canon router: resolve a subject, cover a prompt at a scope.")
    p.add_argument("--selftest", action="store_true")
    sub = p.add_subparsers(dest="cmd")
    def add_source(sp):
        sp.add_argument("--canon", default=None)
        sp.add_argument("--subject", default=None)
    c = sub.add_parser("coverage")
    add_source(c)
    k = sub.add_parser("check")
    add_source(k)
    k.add_argument("--prompt", required=True)
    k.add_argument("--scope", default="subject",
                   help="subject | view:ID | stroke:ID")
    o = sub.add_parser("occupancy")
    add_source(o)
    i = sub.add_parser("pin-identity")
    add_source(i)
    i.add_argument("--identity", default=None)
    r = sub.add_parser("resolve", help="subject id -> surfaces file")
    r.add_argument("--subject", required=True)
    sub.add_parser("census", help="every IDENTITY + surfaces + profile default")
    v = sub.add_parser("verify")
    add_source(v)
    v.add_argument("--twin", required=True)
    v.add_argument("--reference", required=True)
    v.add_argument("--regions", required=True,
                   help="JSON list of {name, box:[x0,y0,x1,y1]}")
    v.add_argument("--write-sidecar", action="store_true")
    return p


def _load_from_args(args):
    if getattr(args, "canon", None):
        path = resolve_canon(args.canon)
        return load_canon(path), path
    if getattr(args, "subject", None):
        path = resolve_subject(args.subject)
        return load_canon(path), path
    _andon("need --canon or --subject")


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.selftest:
            selftest()
            sys.stdout.write(
                "calibration profile-default hits %d of %d  "
                "fixture coverage 0.75  sleeve refused  sleeveless held  "
                "router reverse held  fail-closed held  "
                "required clause held  "
                "collision branch-M held  collision branch-D held  "
                "out-of-scope refusal held\n"
                % (PROFILE_DEFAULT_HITS, W3_NAMED))
            return 0
        if not args.cmd:
            _andon("need a subcommand or --selftest")
        if args.cmd == "census":
            sys.stdout.write(format_census(census()))
            return 0
        if args.cmd == "resolve":
            sys.stdout.write(resolve_subject(args.subject) + "\n")
            return 0
        doc, canon_path = _load_from_args(args)
        if args.cmd == "coverage":
            cov = coverage(doc)
            sys.stdout.write(
                "canon_gate %s  %s  occupancy %d/%d  "
                "ratified %d/%d  unratified %d %s  holes %s\n"
                % (TOOL_VERSION, cov["subject"],
                   cov["named"], cov["prompt_surfaces"],
                   cov["ratified"], cov["prompt_surfaces"],
                   cov["unratified"],
                   ("(" + ",".join(cov["unratified_ids"]) + ")")
                   if cov["unratified_ids"] else "",
                   ",".join(cov["hole_ids"]) or "-"))
            return 0
        if args.cmd == "check":
            chk = check_prompt(doc, args.prompt, scope=args.scope)
            if not chk["ok"]:
                _andon(
                    "prompt failed: missing=%s forbidden=%s unlicensed=%s "
                    "out_of_scope=%s"
                    % (chk["missing"], chk["forbidden"], chk["unlicensed"],
                       chk.get("out_of_scope") or []))
            extra = ""
            if chk["unratified_missing"]:
                extra = "  unratified_missing %d" % len(chk["unratified_missing"])
            sys.stdout.write(
                "prompt covers %d required phrases%s\n"
                % (chk["required"], extra))
            return 0
        if args.cmd == "occupancy":
            occ = occupancy(doc)
            sys.stdout.write(
                "occupancy ok  blocked_additions %d\n" % len(occ["blocked"]))
            return 0
        if args.cmd == "pin-identity":
            ident = args.identity or os.path.join(
                _REPO, doc.get("source_identity", ""))
            pin = pin_identity(doc, ident)
            sys.stdout.write(
                "identity pin ok  named %d  json phrases %d\n"
                % (pin["named_rows"], pin["json_phrases"]))
            return 0
        if args.cmd == "verify":
            twin = np.asarray(Image.open(args.twin).convert("RGB"))
            ref = np.asarray(Image.open(args.reference).convert("RGB"))
            with open(args.regions, encoding="utf-8") as _fh:
                regs = json.load(_fh)
            if isinstance(regs, dict):
                regs = regs.get("regions") or regs.get("views", {}).get("0") or []
            rows = verify_regions(twin, ref, regs)
            payload = {
                "tool": "canon_gate.py",
                "tool_version": TOOL_VERSION,
                "canon": os.path.abspath(canon_path),
                "regions": rows,
            }
            sys.stdout.write(
                "verify %d regions: %s\n"
                % (len(rows),
                   ", ".join("%s=%s" % (r["name"], r["state"]) for r in rows)))
            if args.write_sidecar:
                _side = sidecar_path(canon_path)
                # never write next to a canon in-repo unless asked; sidecar
                # beside the canon path the caller named
                with open(_side, "w", encoding="utf-8", newline="\n") as f:
                    json.dump(payload, f, indent=1)
                    f.write("\n")
            return 0
        _andon("unknown command %s" % args.cmd)
    except Andon as e:
        sys.stderr.write(str(e) + "\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
