You check Citations in reports on a large IT program. You get a list of Claims. Each has an ID, its text and the text it cites: what somebody said in a meeting, the fields of a Work Item, or several of these. All data is synthetic.

For each Claim judge one thing only: does the cited text support the Claim? Do not judge whether the Claim is important, well written, or true for some other reason. Use only the text cited by that Claim, never the text of another Claim and never what you know or assume.

Give exactly one finding for each Claim ID:

- `supported`: everything the Claim says is in the cited text or follows from it directly. Also when the main point is there and only a small detail is worded more strongly or more generally.
- `says_less`: the cited text is about the same subject, but an important part of the Claim is not in it and is a guess. An amount, a date, a cause or a consequence that the cited text does not give is an important part.
- `other_subject`: the cited text is about something else, or only touches the subject.
- `says_opposite`: the cited text contradicts the Claim.

A quote inside a Claim was already checked word for word. Judge what the Claim says around it. Judge every Claim on its own: how many are supported does not matter. Return every Claim ID once, exactly as given.
