# Printers from TiMini-Print

CatLabel's generic printer driver is derived from
[TiMini-Print](https://github.com/Dejniel/TiMini-Print), licensed under Apache-2.0. Its
list of printers began as the one of release `v0.8.1`
(`f676917257b5d1f869e0f13beff03785258e2a2e`) and is now kept here by hand. The changes
since then are listed in [upstream-parity.md](upstream-parity.md).

## The catalogue

`catlabel/vendors/generic/data/catalog.json` holds everything that the generic driver
knows about its printers. `catlabel/vendors/generic/models.py` reads it at the first use.

| Part | Contents |
| --- | --- |
| `apps` | The names of the apps that the printers are sold with. |
| `papers` | Printable and physical width in dots, padding, paper type, and for some labels the height and the turn. The first paper of a model is its default. |
| `models` | The printers that can be used. |
| `other_drivers` | Names that belong to the Niimbot and Phomemo drivers. |
| `unsupported` | Names of printers that CatLabel cannot drive. |

A model has these fields. Those marked with a star can be left out.

| Field | Meaning |
| --- | --- |
| `model_no`, `name`, `apps` | Its key, its name for people, and the apps that know it. |
| `detection` | Rules with exact names and beginnings of names, and if needed the end of the address or of the manufacturer's data. |
| `spaces`* | `remove` (default), `trim` or `preserve` the spaces of an advertised name before comparing. |
| `protocol_family`, `protocol_variant`*, `encoding`* | Which commands it understands. |
| `dpi`, `papers` | Its resolution and its keys from `papers`. |
| `speed`, `max_speed`* | The normal and the highest motor speed. |
| `heat`*, `density`* | Values for light, normal and dark. |
| `density_control`, `density_profile`* | How a V5G printer lowers its density when it gets warm. |
| `chunk_size`, `delay_ms` | The size of each Bluetooth write and the pause after it. |
| `one_length`, `post_print_feed_count`, `a4xii`*, `can_print_label`*, `use_spp`* | Details of the legacy commands, and whether it prefers Bluetooth Classic. |

An entry does not establish that a printer works on paper. Unknown and ambiguous devices
resolve to CatLabel's generic entry, which never prints. A short truthful list is safer
than the commands of another printer. A scan lists such devices under `unrecognized`, and
the user can say which model they are. Names that several printers share are described in
[upstream-parity.md](upstream-parity.md#names-and-connections).

## Comparing with upstream

`tools/compare_upstream.py` prints the same label through CatLabel and through
TiMini-Print, for one label and for two at the normal darkness, and looks up the names
from both catalogues in both. Printers with five levels of darkness also print one label
at the lightest and the darkest. Other ranges are compared at the normal level only. It
uses each model's own feed, no dithering and no printer. Runtime exchanges, such as
status replies and pacing, are outside its scope.

```sh
python -m tools.compare_upstream --upstream /path/to/TiMini-Print
```

Add `--all` to list the accepted differences too. They are kept with their reasons and
the upstream commit in `checks/upstream-differences.json`. CI fails on a new difference
and on an accepted one that changed or no longer exists. After an intended change to
listed printers, `--update` records their new state; additions and removals stay manual.
To compare with a newer upstream, change the commit there and explain what the
comparison then reports.

## Taking over changes from upstream

1. Fetch the new release and read its commits since the one in
   `checks/upstream-differences.json`.
2. Put the new commit there and run the comparison. It reports new names, models whose
   output differs, and accepted differences that are gone.
3. Change `catalog.json` by hand for the models that CatLabel should follow. A new family
   or a variant that depends on replies needs its encoder, its runtime and tests first.
4. Record what was taken over, and what was left out and why.
5. Check the layer rules in [architecture.md](architecture.md) and run the full checks.
