# Receipt reads on repository files

## Question and design

Does the [task-aware first read](ROUTING_CONTROLS.md#does-the-task-add-value-over-file-size-alone)
still help on receipts from existing engineering files? The initial
36 receipts came from generated inputs. Keep the two shipped policies
and their model interface fixed at [1d5a221](https://github.com/momayer718-a11y/praxis-anything/tree/1d5a2211c55f9282a4b10c25ff0f528eb9d14270).
An independent author selects the questions without using the selector
or the earlier answers. Use public Git blobs from that revision. The
questions are written for this evaluation. No personal activity logs
are used.

- Use 24 different inputs, six per command (`digest`, `outline`,
  `slice`, `compact`). Keep each command's actual JSON stdout intact.
  Include 12 English and 12 Chinese requests. Ask four questions each
  about the last item, both ends, the first item, an explicit ordinal,
  the unique middle item and metadata. All positions refer to ordered
  entries in the receipt.
- Compare `static` with `auto`. Both reuse the
  [same implementation](../tests/route_lab/window_host.py) with at
  most two reads including prefetch and failures. The size rule reads a
  receipt up to 512 bytes whole and requests a bounded window otherwise.
  The task rule tries a position or metadata lookup first and uses the
  size rule when the selector declines. Both arms have permission to
  display the entire file. A tool call cannot grant access.
- Use the [same two local models, cache and scoring rules](ROUTING_EVALUATION.md).
  A pass needs exactly the requested JSON values with evidence. Accept
  a single JSON fence in the main score. Also require bare JSON on every
  turn in the strict score. A last or middle element needs visible
  evidence of the array boundary or length.
- Pair both policies on every question. Use both orders, balance
  positions within each order and reverse the first policy for the
  smaller model. Use 1.5B then 4B for order one and 4B then 1.5B for
  order two. Run serially, giving 192 attempts on 24 questions.
- Report the change in completion in percentage points and the fraction
  saved in logical tokens, fresh tokens and total elapsed time for each
  model. Count every attempt including failures. Use all 24 questions
  for the primary comparison. Inspect cost per success, both-success
  pairs, first-prompt equality, order and sensitivity to individual files
  separately. Do not pool the result with the earlier 36.

The procedure and policies are fixed before scoring the new inputs.
