# Design

## Probe Findings

On the solved 10 mm pipe (2026-12-06): 2 000 points evaluated in 0.43 s
(0.21 ms each) from a loaded result file, so a 400 x 400 image takes about
half a minute and the default 200 px side a few seconds. A 12 x 204 mm frame
on the xy plane through the axis showed the fast core and slow walls.

## Decisions

### D1. Sample in the child

The grid goes to the child reader with the request (plane, offset, bounds,
size); it returns one value or null per pixel. Nothing loads results in the
server process (pitfall #85).

### D2. Draw without dependencies

A five-stop ramp (blue, cyan, green, yellow, red) scaled to the values
drawn; grey outside the fluid; a 16 px colour bar after a 6 px gap; an
8-bit RGB PNG from `zlib` and `struct`. The range comes back in the reply
(the image has no text).

### D3. Size

The longest side is `pixels` (8-400, default 200); the other follows the
bounds' aspect.
