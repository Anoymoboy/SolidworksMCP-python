# Design

## Derived configurations

`AddConfiguration2(name, comment, "", options, parent, description, True)`.
The parent is the configuration copied (`copy_from` or the active one), so
`derived` needs no name of its own. The reply reads `IsDerived` and
`GetParent().Name`; a derived request whose parent does not read back is
an error naming `delete_configuration`, since the configuration exists.

## Display states

All four work on the active configuration (`GetActiveConfiguration`) of a
part or an assembly; a drawing is refused. `GetDisplayStates()` lists the
active one first, so `active` is the first name and no view call is needed
(`IModelView.GetDisplayState` raised "Parameter not optional"). Each call
re-reads the list: a name missing after add or rename, or not first after
apply, is an error. Names match ignoring case, as the other name lookups.

## Auto-explode

`AutoExplode()` adds a step whose distance and transform read zero, so the
move is read from every component's `Transform2` before and after. The
view is shown if it is not. No step, a False return, or no component
moving more than 0.01 mm is an error. An assembly that already has steps is
refused: adding an automatic chain to a hand-made view would mix the two.

## Mock

Display states per document and configuration, the first
`<config>_Display State 1`; auto-explode moves every component but the
first 25 mm along z.
