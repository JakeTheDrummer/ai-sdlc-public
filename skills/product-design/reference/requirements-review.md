# Stages 5–6: requirements, then feasibility/downstream review

## Stage 5 — gather requirements

**Goal:** an explicit, numbered list of functional and non-functional requirements that the
user has actually confirmed — not a list you inferred and moved past.

1. Translate the settled feature shape (stage 3, plus any mockup reaction from stage 4) into
   two lists:

   **Functional requirements** — what the system must do. Write each as a testable
   statement, not a vague goal:
   - Bad: "Users can manage their characters."
   - Good: "A user can rename an existing character without affecting its generated images."

   **Non-functional requirements** — constraints on how it must do it. Prompt yourself (and
   the user) across the usual categories, including only what's actually relevant:
   performance/latency, scalability, security/auth, privacy/data handling, availability,
   observability/logging, accessibility, i18n/localization, compatibility (browsers,
   platforms, API versions), cost, and operational concerns (deployability, migrations).

2. Show the full list to the user. Explicitly ask: does this match what you expect? What's
   missing, wrong, or out of scope? Treat silence-then-agreement as weaker confirmation than
   an active "yes" — if the list is long or the feature is consequential, ask them to
   actually scan it rather than accepting a quick skim.

3. Number the requirements (e.g. `FR-1`, `FR-2`, `NFR-1`) — stage 6, `/deliver goal` and `/pm` all refer back
   to these ids, and stable ids make later loops ("FR-3 conflicts with X") much easier to
   track than re-describing requirements in prose each time.

Do not proceed to stage 6 until the user has confirmed this list.

## Stage 6 — feasibility & downstream-effects review (agent)

**Goal:** catch conflicts with the real codebase before they surface mid-implementation,
and route back to vision (stage 2) when a requirement genuinely can't stand as written.

1. Spawn an agent (general-purpose, or `Explore` if the check is narrow) with a
   self-contained prompt containing:
   - The grounding point (branch/commit).
   - The full numbered requirements list from stage 5.
   - The stage 1 background summary, if one exists — the agent shouldn't have to
     re-derive context you already have.
   - What to check, per requirement: does anything in the current architecture conflict
     with it (data model shape, existing invariants, a dependency rule from the project's
     own conventions file, an external system's constraints)? Would satisfying it break or
     degrade an existing feature? Is there missing groundwork it silently depends on (a
     migration, a new external service, an auth change)?
   - What to report: a short list of findings, each tagged to the requirement id it affects,
     each with a concrete reason — not a vague "might be tricky". Findings should be
     specific enough that the user (and the design doc later) can act on them without
     re-investigating.
   - Explicitly read-only: no edits, no commits.

2. Review the findings yourself before presenting them — drop anything speculative or
   already addressed by the requirement as written.

3. Classify what comes back:
   - **Nothing, or only minor notes** → proceed to stage 7, carrying the notes into the
     design doc's "risks" section.
   - **A real conflict** (a requirement can't be satisfied as stated, or satisfying it would
     break something the user would consider unacceptable) → **loop back to stage 2**. Tell
     the user plainly: which requirement, what the agent found, and that the vision/shape
     needs to adjust before requirements can be finalized. Then re-walk stages 3–6 for the
     affected area (not necessarily the whole feature from scratch).

4. Once this stage comes back clean, or the user has explicitly accepted a noted risk in
   place of resolving it, move to stage 7.
