# design/ — Claude Design canvas snapshot

Live canvas: https://claude.ai/artifact/1JU44HZPhX6jdKzRcfWjk4 (edit there; this is a copy).

`canvas/*.dc.html` are the artboards' source (Claude Design component format;
they need the canvas runtime to render). Use them for layout, copy and colours
when building `web/`. Frames are 405×720 (9:16).

| File | Screen |
|---|---|
| `Main.dc.html` | Landing: username, "Wrap my year", weekly-email opt-in |
| `S01-Intro.dc.html` … `S05-Persona.dc.html` | Slides: intro, rating, openings, giant slayer, persona |
| `Empty-NoGames.dc.html` | `slides: null` state |

Tokens: bg `#101114`, card `#1A1C22`, line `#343743`, text `#F3EFE6`,
soft `#C9CCD6`, muted `#A9ADBA`, accent `#FFB547`, blue `#7C9CFF`,
green `#5FD3A3`, orange `#FF8A5C`. Space Grotesk 700 headings, Inter body.
