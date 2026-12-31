# Zoom: how this mandala is meant to be read

Note 2026-12-31. `co-authored`: the quoted lines are the owner's own words, everything else is Claude's (Anthropic) reading of them and of the
code. CC0. Nothing in the code changed.

## The owner's words `[stated]`

> "That was the intent of my mandala zoom in and zoom out"
>
> "Thats why the zoom in and out are so important… each offers something the other may be blind at… the way I use it is multiple zoom ins and
> multiple zoom outs."
>
> 2026-12-31

> "you can scope in and out of any given problem. So if you scope in, like, just for a sample illustration, you see a geometric shape. … You scope
> in, and now you see the line, and you scope in more or onto a different side, you see the angle. … Or you could scope all the way... you can zoom
> out, in which case you can see how that shape connects to other shapes. And the spider web of relational and interconnectedness among those shapes."
>
> 2026-09

> "Zoom out catches connections to physics that a zoom in cannot.  Imagine a lab specimen of study of plant action in a frozen environment.  Zoom out
> to see that specific study was disconnected from the real world. It had value within specific scope for very certain things within certain
> conditions only.  More variables and dynamics were interacting in the real world outside that study"
>
> 2026-12-31

Claude's line beside it: a zoom in reports what happens inside its scope and cannot see whether that scope matches the world; the zoom out reads
that boundary and cannot see what happens inside it. The two are not rival answers to one question.

## The shape of it `PROPOSED`

One object. The zoom is how it is being read, not a different object at each level.

```text
                 sees                          blind to
  web            what the shape touches        how any one joint is made
   ^ v
  shape          the whole at once             what it is part of, what it is made of
   ^ v
  line           one run, in order             the sides that aren't on the run
   ^ v
  angle          one joint, from this side     the other sides, and the whole

  used:  in, out, in, out ...  and a turn to another side on the way
```

- A thing seen at one zoom and missing at the next is a reading, not an error in either.
- What was seen goes along on the next move, or that move starts blind again.
- Going out makes unlike things look alike. Going back in shows what that dropped.
- Say which zoom a statement was made at. Without it, a reader can't tell an angle from a shape.

One pass over two things, as an example `ILLUSTRATIVE`:

```text
  in     rock dug for copper      wax built for honey         nothing alike
  out    weight spent to hold a kilogram                      one kind of thing
  in     the rock is moved once   the wax is filled again     not one kind of thing
  out    what holds once, what holds again and again          a question neither gave alone
```

## What the code does today

Note 2026-12-31. The owner `[stated]`:

> "The repo solver was what the past was able to do before within its constraints; not what the reasoning is capable of."

Claude's line beside it: this section records what one solver does, not a bound on the zoom. A gap below is a gap in that code.

Read at main `25ee41e2`, and run on small cases (N = 15 and 143, 2 to 4 sweeps). The solver names its sweeps by ring: its "outward" sweep, inner
ring to outer, is the zoom in here, and its "inward" sweep is the zoom out.

| Place | What is there |
|---|---|
| `holographic_mandala.py`, `renormalization_solve` | Goes in and out several times: three sweeps by default, from the coarse inner ring to the fine outer ring, back, and again |
| `mandala_bloom/` | Two linked levels: a point in the large space, and a curve in its own small one. Its README says the link pulls both ways in training; read only, not run here |
| `experiments/edge4_multilevel.py`, `run_multilevel` | Goes in and out in cycles on SAT, and does hand back: from the second cycle on, the fine answer is projected up and the coarsest level starts from it (lines 213 to 219) |

Four gaps, `OWED`:

1. **In `renormalization_solve`, the way back carries nothing.** The coarse ring's answer is handed to the finer ring on the way in. On the way out no answer is handed over: the
   code calls `_propagate_solution` on the outward sweep only, and in the run every hand-off went from coarse to fine. The fine rings still count
   in the energy score. So what the close look found reaches the wide look only as a penalty, not as something seen. The file's opening says
   "Corrections propagate bidirectionally"; that line stays as it is, with this note beside it.
   The SAT experiment in the table above does carry the answer back, and its own record can't say whether that helps: most solved runs finished
   inside the first cycle, before anything was handed back (`P=np-hypothesis.md`, the EDG_006 result).
2. **No record of what each zoom saw.** The solver keeps each ring's latest answer, but nothing says what one ring showed that another missed.
3. **No zoom a reader can turn.** The levels are inside the solver. Someone reading a shape here can't ask for the line, the angle or the web.
4. **No turn to another side.** The owner's words have two moves: in and out, and "onto a different side" at the same zoom. The code has
   only the first. Nothing looks at one ring from another side or basis.

Found by an outside reader's check of this note (2026-12-31), checked again here at `25ee41e2`:

- In that solver, the way in also wipes. On every outward sweep `_propagate_solution` writes over the whole finer ring: linked cells take the coarser cell's
  state, the rest take the coarser ring's most common state (lines 653 to 668). So on sweep 2 what the fine ring found on sweep 1 is
  replaced, not added to.
- Every ring's anneal there starts hot again, at `T_start` (3.0 by default, line 562). Anything handed over is mostly shaken loose before the
  ring settles.
- Only factorization gives that solver's rings different views. For SAT the coarse clauses are never read (the dated notes at lines 257 to 269), so
  every ring sees the full problem.

The next experiment, not run in this solver: hand what each ring found to the next one in both directions, as a lean on the energy rather than a
write-over, with the start temperature lowered on later sweeps, on factorization only. Keep for each sweep what changed because of it, and
run the same problems with today's code beside it. Said before running: it can also make things worse, by passing a wrong fine answer back
up. Note 2026-12-31: that is an experiment on that solver. Whatever it shows about that solver says nothing about what the zoom can do.

Note 2026-12-31, Claude's line, on the run that now sits in `experiments/zoom_multiscale_control.py` with its write-up
`experiments/ZOOM_ADDENDUM_2026-12-31.md`: that is a zoom in on one lattice built for the test. It says what those arms did there, and nothing
about what the zoom is worth. Its own text and numbers stand as its authors wrote them and are not repeated here.

## Not checked

- Whether handing answers back up helps any problem in this repo.
- Whether other files hold a zoom under another name. The search was for zoom, scope, resolution and multi-scale, not a full read.
