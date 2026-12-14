# Recorded model responses for synthesis

Every file here was **written by hand**. None is a real model's answer, and no call to a
provider was made to produce one (an M1 rule). Each is in the shape of a Messages API
response: `content` blocks, a `stop_reason` and `usage`. The identifiers, names and
figures in them are invented and match the synthetic items in `../test_synthesis.py`.

| File | What it stands for |
|---|---|
| `notes.json` | Two acceptable notes |
| `no_notes.json` | An acceptable answer with nothing to say |
| `link_in_note.json` | One good note and one that contains a bare domain |
| `cites_withheld_item.json` | A note citing an item that was not in the prompt |
| `wrong_shape.json` | A note of a kind the contract does not have |
| `too_long.json` | A note longer than the contract allows, which the schema sent to the provider does not say |
| `not_json.json` | Text that is not JSON |
| `declined.json` | The model declining (`stop_reason: refusal`) |
| `truncated.json` | An answer cut off at the output limit |

A protected path (ADR-006): a change here is declared in its pull request, with the reason.
