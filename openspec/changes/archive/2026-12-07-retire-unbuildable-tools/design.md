## Context

Each retired tool was registered with a "Not available yet" description and
a `planned` support level. Triage of the remaining planned tools split them
into those with a real API route (kept for later work) and these fifteen.

## Goals / Non-Goals

**Goals:** remove every trace of the fifteen tools so the support-level check,
the catalog and the counts agree.

**Non-Goals:** building the remaining planned tools; changing `execute_macro`,
`generate_vba_macro_recorder` or `create_template`, which stay.

## Decisions

- Remove rather than keep as `not_supported`: a placeholder that can never be
  built is noise in every client's tool list.
- `sketch_tutorial_simple_hole` stays; `tutorial_simple_hole` was its
  duplicate.
- Recording a macro is documented as "No API route"; running one stays
  available through `execute_macro`.

## Risks / Trade-offs

- A client scripted against a retired name breaks -> each only returned
  `not_supported`, so no working flow depended on it.
