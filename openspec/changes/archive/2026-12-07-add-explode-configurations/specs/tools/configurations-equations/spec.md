## ADDED Requirements

### Requirement: Assemblies have configurations too
`add_configuration`, `activate_configuration` and `delete_configuration`
SHALL work on an assembly as on a part, with the same replies and errors.
Dimension values per configuration, design tables and equations stay
part-only.

#### Scenario: A second assembly configuration
- **WHEN** `add_configuration` makes `Spread` in an assembly
- **THEN** the reply lists `Default` and `Spread`, `active` is `Spread`, and
  `activate_configuration` switches back to `Default`
