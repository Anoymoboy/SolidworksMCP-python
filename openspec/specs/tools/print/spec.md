# tools/print Specification

## Purpose
Lets an agent print a drawing, part or assembly to a printer the user has,
with no dialogs.

## Requirements
### Requirement: The active document is printed
The server SHALL register `print_document` (optional `printer`, `sheets`,
`copies`, `output_file`). It SHALL print the active document to the named
installed printer (or the default) with the sheets and copies asked for,
and when it prints to a file SHALL reply with the file's size and pages. An
unknown printer, a file printer without `output_file`, bad sheets or copies,
a range past the last sheet and no open document SHALL be errors with
nothing printed.

#### Scenario: A two-sheet drawing to PDF
- **WHEN** a two-sheet drawing is printed to Microsoft Print to PDF with an
  output file
- **THEN** all sheets give a 2-page PDF, and sheet 1 with two copies gives
  2 pages

### Requirement: Every adapter layer exposes print_document
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `print_document`, the mock with the same
names and errors.

#### Scenario: Mock print
- **WHEN** the mock prints sheets 1-2 to a file
- **THEN** the file has 2 pages
