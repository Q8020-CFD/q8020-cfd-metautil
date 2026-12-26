# Result registries

A result registry is a git repo of cards that describe data held elsewhere. This
doc has two halves. The guide says what a registry is, how to read one, and how
to add a source to one. The reference after it states the format, spec version
0.6: every field, rule and check, each once.

**Guide**

- [What a registry is](#what-a-registry-is)
- [Reading a card](#reading-a-card)
- [From QC4PDE to a data set's fields](#from-qc4pde-to-a-data-sets-fields)
- [Getting the values](#getting-the-values)
- [Adding a source](#adding-a-source)

**Reference**

- [Layout](#layout)
- [Cards](#cards)
- [Front matter](#front-matter)
- [Body sections](#body-sections)
- [Fields](#fields)
- [Runs and where](#runs-and-where)
- [The check record](#the-check-record)
- [The q8020-reg command](#the-q8020-reg-command)
- [Checks](#checks)
- [Spec versions](#spec-versions)
- [Landing pages](#landing-pages)
- [FAIR](#fair)
- [Limits](#limits)

## What a registry is

A registry holds metadata only. It points to the repos where the data lives, and
never writes to them, so it can describe data its keepers do not own and cannot
change.

Registries nest. The QC4PDE consortium's registry lists the Q8020-CFD registry
as one of its entries, and the Q8020-CFD registry lists two data repos:

```
QC4PDE registry                      qc4pde/qc4pde-result-reg
  q8020-cfd                          the Q8020-CFD registry, of kind registry
    q8020-cfd-experiments            Q8020-CFD's own runs, in 15 test sets
    qcfd-lab-qlbm-hardware           TU Delft QCFD Lab's QLBM resource estimates
```

| word | meaning |
|---|---|
| data repo | a git repo of runs, each run's data and metadata kept together |
| run | one directory or one file holding one run's metadata and outputs |
| card | a Markdown file: machine-readable front matter, then a body for people |
| registry card | `registry.md`: the registry's own card |
| repo card | one per data repo or registry the registry lists |
| test set | a named set of folders in a data repo, such as the Cole-Hopf movies |
| test-set card | the card of one test set |
| data card | a test-set card, or a repo card of a data repo with no test-set cards |
| field | a named value of a run, such as `qubits`, with a meaning, a unit and a type |
| Fields table | a data card's table of every field of its runs, and where each value sits in a run |
| check record | `checks/<id>.yaml`: when a data repo's cards were last checked against its data, and what was reached |

## Reading a card

GitHub renders a card as a page: the front matter as a table at the top, then the
body. The front matter is for programs. The body is for people and says what the
front matter cannot. Body sections have fixed names in a fixed order, so a
question has the same heading on every card.

| to find out | look at |
|---|---|
| what the data is | the Summary section |
| whether you can get it | `access`, and the Access section |
| whether you may reuse it | `license`, and the License and reuse section |
| who made it, and how | the Provenance section, and `generated_by` |
| which values its runs carry | the Fields section |
| what to distrust | the Quality and known issues section |
| when the fields were last checked against the data | the repo card's check record |

The [Fields](#fields) table gives one row per field: its name, meaning, unit,
UCUM code, type, and where its value sits in a run. Each data card's table is
complete: no card inherits a field.

## From QC4PDE to a data set's fields

On GitHub, by links and folder listings alone:

1. At the QC4PDE registry's root, open `entries/`, then `q8020-cfd.md`. Its `url`
   is the Q8020-CFD registry.
2. At the Q8020-CFD registry's root, the README links `registry.md`,
   `entries/` and `checks/`.
3. In `entries/`, `qcfd-lab-qlbm-hardware.md` is the Delft data, with its Fields
   table; `checks/qcfd-lab-qlbm-hardware.yaml` is its check record.
4. The folder `entries/q8020-cfd-experiments/` holds the experiments repo's
   test-set cards: HHL runs in `fvm-hhl-ibm-pubs.md`, Cole-Hopf runs on IBM
   hardware in `ch-hardware.md`. The repo card links the folder, and its check
   record covers every card in it.

## Getting the values

`q8020-reg terms` lists a card's fields. `q8020-reg extract` reads a local
checkout of the card's data repo and writes one row per run, with one column per
field. Neither needs the network, and neither writes to the data.

Clone the registry and the data repo side by side, check the data out at the
commit the card's `ref` names, and work from the registry's root:

```
git clone https://github.com/QCFD-Lab/qlbm-hardware ../qlbm-hardware
git -C ../qlbm-hardware checkout eabe6bb
```

The Delft card's fields, one line per field:

```
q8020-reg terms qcfd-lab-qlbm-hardware
```

Its 164 runs as CSV, with `--json` for one JSON object per run instead:

```
q8020-reg extract qcfd-lab-qlbm-hardware --data ../qlbm-hardware
```

```
run,card,case,code_family,result_kind,grid_x,grid_y,grid_points,num_obstacles,...
qlbm-hardware-output/resource-estimates/abqlbm-depth-grid/reports/abqlbm_16x16__hypo...
```

How many runs carry each field:

```
q8020-reg extract qcfd-lab-qlbm-hardware --data ../qlbm-hardware --summary
```

```
CARD qcfd-lab-qlbm-hardware runs=164
  case 164/164
  ...
  scheduled_duration_s 139/164
  critical_path_time_s 164/164
```

A repo card's summary covers each of its test-set cards. For one test set of
the experiments repo, cloned as `../q8020-cfd-experiments`:

```
q8020-reg extract q8020-cfd-experiments/ch-hardware --data ../q8020-cfd-experiments --summary
```

[The q8020-reg command](#the-q8020-reg-command) gives every output line and exit
status.

## Adding a source

A data repo or another registry joins a registry by pull request. A tool drafts
the cards from the data; you complete them, check them against the data, and
commit them with the check's record. Nothing is written into the data repo.

**What you provide**

| what | where | when |
|---|---|---|
| a checkout of the data repo, or its URL and a ref | anywhere | always |
| each field's meaning, unit and UCUM code, and the card's prose | the drafted cards | always |
| test-set cards | `entries/<id>/<test-set id>.md` in the registry | only where [Cards](#cards) calls for them |
| a `LICENSE`, and ideally a `CITATION.cff` | the data repo | by the data's holder, not the registry; the card records what the holder states |

**What the tools make**

| step | you run | gives |
|---|---|---|
| 1 | `q8020-reg new-card` | a draft card: `url`, `ref`, the runs rule it found, and one Fields row per field the runs carry, with a `TODO` for each cell a person must write |
| 2 | `q8020-reg extract <card> --data <checkout> --summary --unannounced` | per card, the runs found, how many carry each field, and the fields no row reads |
| 3 | `q8020-reg check --data <entry>=<checkout> --record` | `ERROR`, `WARN`, `DATA` and `NOTE` lines, `OK` or `FAIL`, and the repo card's check record |
| 4 | the pull request | `q8020-reg check`, run by [CI](#ci), which reads the record |

**The procedure**

1. Clone the registry, and install the tools:

   ```
   pip install "q8020-cfd-metautil[registry] @ git+https://github.com/Q8020-CFD/q8020-cfd-metautil@main"
   ```

2. Clone the data repo beside the registry, as in
   [Getting the values](#getting-the-values), and from the registry's root
   draft the repo card. For the Delft data:

   ```
   q8020-reg new-card --data ../qlbm-hardware --scope 'qlbm-hardware-output/resource-estimates/*/reports' --exclude 'qlbm-hardware-output/resource-estimates/v2/**' --entry qlbm-hardware-draft --registry .
   ```

   ```
   wrote entries/qlbm-hardware-draft.md: 164 runs (files qlbm-hardware-output/resource-estimates/*/reports/*.json, exclude [...]), 190 rows to complete
   ```

   `--data https://github.com/QCFD-Lab/qlbm-hardware --ref eabe6bb` drafts from
   the repo's URL instead, with no clone of your own.
3. Complete the draft: uncomment and fill in the front matter lines it lists,
   write the body sections, and for each row its meaning, unit and UCUM code.
   Check each type, and rename a row where a better name exists. Keep every row
   some run gives a value, failed runs included ([Max case](#max-case)); merge
   or drop only the rows that section says are not fields of their own. Then
   delete the comment that counts them. For a repo with several test
   sets, draft one test-set card per set with
   `--test-set <repo id>/<id> --scope <folders> --registry .`, and give the repo
   card no Fields section.
4. Measure the card against its data, and fix what it shows: a row found in
   fewer runs than hold its value, whose where misses a file some runs keep it
   in; a field some run carries that no row reads, a failed run's included; a
   folder marked `EMPTY` whose runs the rules miss. A row found in few runs
   because few runs carry its value stays.

   ```
   q8020-reg extract qlbm-hardware-draft --data ../qlbm-hardware --summary --unannounced
   ```

5. Check every data card against its data, and fix what it reports until it
   gives `OK`. Here the experiments checkout is named, and Delft is cloned from
   its `url` at its `ref`:

   ```
   q8020-reg check --data q8020-cfd-experiments=../q8020-cfd-experiments --record
   ```

   Without `--record`, nothing is written.
6. Commit your cards and `checks/<id>.yaml` together, and open the pull
   request. A card edited later needs step 5 again, or CI warns that its check
   is stale.

## Layout

```
README.md                 the registry's landing page, written by hand
LICENSE                   the license of the registry's own content
CITATION.cff              how to cite the registry, optional
registry.md               the registry card, written by hand
entries/<id>.md           one repo card per data repo or registry
entries/<id>/*.md         the test-set cards of that repo
checks/<id>.yaml          a data repo's check record, written by q8020-reg check --record
.github/workflows/        CI that runs q8020-reg check
```

The schemas and the checker ship with metautil, not with each registry. Cards
live only in a registry repo, never in a data repo. A folder `entries/<id>/` has
its repo card, `entries/<id>.md`, beside it.

### Card keys

Within a registry, a repo card's key is its id, and a test-set card's is
`<repo id>/<test-set id>`. Across registries, the registry id goes in front:
`<registry id>/<repo id>[/<test-set id>]`. Ids are unique by convention, not by
any authority.

### Links

A relative link in a card body or `README.md` names a file that exists inside
the registry. Links with a scheme, such as `https:`, anchors, and links inside
code are not checked.

### Crawling

A program that reads registries reads `registry.md` and takes the spec version
from its `registry` field; reads `entries/*.md`, and each repo card's test-set
cards in `entries/<id>/`; follows each repo card of kind `registry` to its `url`
at its `ref`, and starts again there; skips a registry id it has already seen;
and reports a child it cannot read, then goes on. A registry's visibility says
nothing about its entries': a public registry may list private data.

## Cards

A card is YAML front matter between `---` lines, then a Markdown body. Front
matter keys are flat and named after DataCite, schema.org and DCAT. A key appears
at most once in a mapping. Keys this doc does not list are allowed and ignored.

| card | file | DCAT |
|---|---|---|
| registry card | `registry.md` | `dcat:Catalog` |
| repo card | `entries/<id>.md` | a `dcat:CatalogRecord` about a `dcat:Dataset` (`kind: data`) or a `dcat:Catalog` (`kind: registry`) |
| test-set card | `entries/<repo id>/<test-set id>.md` | a `dcat:Dataset` that `dcterms:isPartOf` its repo card's |

A data repo whose runs fall into several test sets has one test-set card per
set. Its repo card then has no `## Fields` section: its body says what the repo
holds and links the folder of its test-set cards, `entries/<repo id>/`, without
listing them, since the folder is what makes a card one of them. A data repo
of one test set, such as Delft's, has a repo card with its own Fields table.

### Versions

The registry card's `registry` names the spec version, `"0.6"`, and selects the
rules for every card. A test-set card's front matter begins
`test_set: "0.6"`; a repo card has no version field.
[Spec versions](#spec-versions) says how older ones are checked.

### Facts from the repo card

A test-set card takes each front matter fact it leaves out, such as `url`,
`ref`, `license` or `runs`, from its repo card. A repo card takes none from the
registry card. No card takes a field of the runs from another:
[Fields](#fields).

### Shapes

The values of these shapes are checked wherever a field takes them.

| shape | form |
|---|---|
| id | lowercase letters, digits and single hyphens, `^[a-z0-9]+(-[a-z0-9]+)*$` |
| date | ISO 8601 `YYYY-MM-DD`, read as a string |
| doi | a bare DOI, `^10\.\d{4,9}/\S+$`, with no `https://doi.org/` prefix |
| license | `none-stated`, or an SPDX expression: ids from `[A-Za-z0-9.+-]`, and parentheses, joined only by `AND`, `OR` and `WITH` |
| org | a string, or `{name, ror}`, `ror` optional |
| person | `{name, orcid, affiliation, ror}`, all but `name` optional; `orcid` like `0000-0002-1825-0097`, `^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$`; `ror` the bare id, `^0[a-z0-9]{8}$` |
| software | `{name, url, version}`, `version` optional: a tag or commit |
| identifier | `{scheme, value}`, `scheme` one of `swhid`, `handle`, `ark`, `arxiv`, `url` |
| relation | `{relation, id}`: `relation` a DataCite relation type; `id` a DOI, a URL or a card key across registries |
| funding | `{funder, ror, award}`, `ror` and `award` optional |
| media type | an IANA media type, `^[a-z]+/[a-z0-9.+\-]+$`, such as `application/json` |
| contact | an email, optionally with `mailto:`, or an `http(s)` URL |
| globs | a glob or a list of globs; see [Runs and where](#runs-and-where) |

The DataCite relation types: IsCitedBy, Cites, IsSupplementTo, IsSupplementedBy,
IsContinuedBy, Continues, IsDescribedBy, Describes, HasMetadata, IsMetadataFor,
HasVersion, IsVersionOf, IsNewVersionOf, IsPreviousVersionOf, IsPartOf, HasPart,
IsPublishedIn, IsReferencedBy, References, IsDocumentedBy, Documents,
IsCompiledBy, Compiles, IsVariantFormOf, IsOriginalFormOf, IsIdenticalTo,
IsReviewedBy, Reviews, IsDerivedFrom, IsSourceOf, IsRequiredBy, Requires,
IsObsoletedBy, Obsoletes, IsCollectedBy, Collects.

### Values by URI

Cards keep short values, each standing for a URI that a reader or an export can
expand:

| value | stands for |
|---|---|
| `license` | `https://spdx.org/licenses/<id>.html` |
| `access` | the EU access-right term below |
| `relation` | the DataCite relation type of that name |
| `orcid`, `ror` | `https://orcid.org/<orcid>`, `https://ror.org/<ror>` |
| a Fields row's UCUM | the UCUM unit of that code |
| a Fields row's type | `xsd:integer`, `xsd:double`, `xsd:string`, `xsd:boolean`, `xsd:dateTime` |

`access` stands for a term of
`http://publications.europa.eu/resource/authority/access-right/`: `public` for
`PUBLIC`, anyone can read the data; `restricted` for `RESTRICTED`, available on
request to `contact`; `non-public` for `NON_PUBLIC`, not available.

## Front matter

Cards: R the registry card, E a repo card, T a test-set card. Fields are
grouped by the FAIR letter they serve most.

**Findable**

| field | cards | required | content | maps to |
|---|---|---|---|---|
| `registry` | R | yes | the spec version, `"0.6"` | |
| `test_set` | T | yes | the spec version, `"0.6"`, the front matter's first key | |
| `id` | R E T | yes | an id; on E and T the file name without `.md` | DataCite Identifier (local) |
| `title` | R E T | yes | a name | `schema:name`, `dcterms:title` |
| `kind` | E | yes | `data` or `registry` | `dcat:Dataset` or `dcat:Catalog` |
| `description` | R E | yes | 50 to 5000 characters of plain text: the abstract a search engine shows | `schema:description`, `dcterms:description` |
| `keywords` | R E T | no | a list of strings | `schema:keywords`, `dcat:keyword` |
| `result_kinds` | E T | no | each kind held, once: `hardware` (run on a quantum device), `simulator` (run on a simulator or emulator, ideal or noisy), `estimate` (nothing run: resource estimates, transpile statistics) | |
| `doi` | R E | no | a doi naming exactly what the card describes, at its `ref` | DataCite Identifier, `schema:identifier` |
| `concept_doi` | R E | no | a doi standing for all versions | DataCite IsVersionOf |
| `identifiers` | R E | no | a list of identifier, such as a Software Heritage SWHID | DataCite AlternateIdentifier |
| `creators` | E | no, recommended | who made the data, not who wrote the card: a list of person | DataCite Creator, `schema:creator` |
| `publisher` | R E | no | an org | DataCite Publisher, `schema:publisher`, `dcterms:publisher` |
| `issued` | E | no | a date: when the holder first released the data | DataCite PublicationYear, `schema:datePublished` |
| `version` | E | no | the holder's version label | `schema:version` |
| `listed` | E T | no | a date: when the card was first filed | CatalogRecord `dcterms:issued` |
| `verified` | E | no | on `kind` `registry` only: a date, when the card was last checked against the registry it lists; a data card has none, its [check record](#the-check-record) says when it was checked | CatalogRecord `dcterms:modified` |

**Accessible**

| field | cards | required | content | maps to |
|---|---|---|---|---|
| `url` | R E | yes | the repo's URL; on R, the registry's own | `dcat:accessURL`, `schema:url` |
| `ref` | E | no, recommended | the tag or commit the card describes, so it describes a fixed object; a branch only for a registry, which moves by design | `schema:version` with `url` |
| `access` | E | yes | `public`, `restricted` or `non-public` ([Values by URI](#values-by-uri)) | `dcterms:accessRights` |
| `contact` | R, and E unless `access` is `public` | yes | a contact | `dcat:contactPoint` |
| `formats` | E T | no | the media types of the run files | `dcat:mediaType`, `schema:encodingFormat` |
| `stats` | E | no | on `kind` `registry` only: `experiments`, `runs` and `size_bytes`, each an integer of 0 or more, and `counted`, the date they were counted; a data card has none, its check record gives its runs | `schema:contentSize` |

**Interoperable**

| field | cards | required | content | maps to |
|---|---|---|---|---|
| `conforms_to` | E | no | a URL or a list of URLs: the run metadata convention, such as [experiment_metadata_schema.md](experiment_metadata_schema.md) | `dcterms:conformsTo` |
| `runs` | E T | no | how to find the runs ([Runs and where](#runs-and-where)) | |
| `scope` | T | yes | globs, repo-relative, naming the folders the test set is in | |
| `related` | R E T | no | a list of relation | DataCite RelatedIdentifier |

**Reusable**

| field | cards | required | content | maps to |
|---|---|---|---|---|
| `license` | R | yes | the license of the registry's own content, its cards | `schema:license`, `dcterms:license` |
| `license` | E | yes | the license the data's holder states, or `none-stated` | DataCite Rights |
| `license` | T | no | only where the test set's license differs from its repo card's | DataCite Rights |
| `rights_holder` | E | no | who holds the copyright, as the holder states it | `dcterms:rightsHolder` |
| `cite_as` | E | no | what the holder asks reusers to cite: a DOI, a URL, or the path of a `CITATION.cff` in the data repo; without it, `doi` | Signposting `cite-as` |
| `generated_by` | E T | no | the software that made the runs, a list of software | DataCite IsCompiledBy |
| `funding` | R E | no | a list of funding | DataCite FundingReference, `schema:funder` |

### Holder-stated facts

`license`, `creators`, `rights_holder`, `doi` and `cite_as` are recorded as the
data's holder states them. A registry never assigns, implies or defaults a
license for data it lists: `license: none-stated` means the holder states none,
and reuse beyond what law allows needs the holder's permission.

## Body sections

The body is prose for people, and says what the front matter cannot. Each card
kind has its own sections:

| section | R | E | T | what it holds |
|---|---|---|---|---|
| `## Summary` | req | req | req | what the data or registry is, who made it and why, what questions it answers, how it relates to the program |
| `## Membership` | req | | | how a repo or registry joins |
| `## Access` | req | req | | on E, how to get the data: visibility, whom to ask, size, Git LFS, how to clone only what is needed; on R, the registry's own visibility and how to ask for access to its entries |
| `## License and reuse` | req | req | | the holder's license, or that none is stated and what that means; any conditions; how to cite |
| `## Provenance` | | req | opt | who made the data, with what code and versions, how its metadata was captured (written by the code, harvested, groomed by metapatches); who listed the card and whether the holder reviewed it |
| `## Structure` | | opt | opt | the layout in prose: experiments, runs, file formats, where run metadata sits |
| `## Fields` | | req on `kind` `data` with no test-set cards; none with them | req | the [Fields](#fields) table, then notes on its rows |
| `## Quality and known issues` | | opt | opt | runs left out and why, folders that hold no run, disagreements, failures kept, caveats on accuracy |
| `## Related` | | opt | opt | papers, other data sets, other cards, in prose |

### Section order

A body may start with one `# Title` line, and has no other level-1 heading. After
it, every level-2 heading comes from the card kind's list, in the table's order,
each at most once; on R the order is Summary, Membership, License and reuse,
Access. Level 3 and below are free. No text comes before the first level-2
section. A required section with nothing to say holds `None known.`.

### No restated values

A body does not restate a front matter value: a license, a ref, a date or a
count lives in the front matter only. The check looks for these values, of 4
characters or more, as whole words in the body: `license`, `ref`, `doi`, `url`,
`listed`, `verified`, `issued`, a number under `stats`, and `stats.counted`.
Values other than `url` and `doi` are not sought inside the body's URLs.

## Fields

A data card's `## Fields` section holds one Markdown table with this header:

```
| field | meaning | unit | UCUM | type | where |
```

| column | content |
|---|---|
| field | lowercase letters, digits and `_`, once per table |
| meaning | what the value means, in plain text |
| unit | its unit for people, or `none` |
| UCUM | a UCUM unit code, with no whitespace, for an `integer` or `number`; else empty |
| type | `integer`, `number`, `string`, `boolean` or `datetime`; a `string`, `boolean` or `datetime` has unit `none` |
| where | where the value sits in a run ([Where](#where)), or `= <value>` for one value for every run, read as the row's type |

A literal `|` in a cell is written `\|`. A where cell may be written as one code
span, `` `...` ``, which is read without its backticks; the tools write every
where cell that way, since GitHub would otherwise italicize the text between two
`*` of a glob. A row with `TODO` in its meaning, unit, UCUM or type, as
[`new-card`](#new-card) writes it, is an error until completed. Notes on the rows
go in prose after the table.

The table lists every field of the card's runs, and only those: a card inherits
no row, and `q8020-reg terms` lists the table's rows in order.

### Max case

The rows are the max case: the union of the fields over every run the card
finds, successful and failed, not the fields its runs share. A field any run
carries has a row, whether every run carries it or only some: the outputs a
successful run writes and a failed one does not, the error a failed run
records, a setting one experiment of the set adds. A row is never dropped for
being empty in some runs; the Quality and known issues section says which runs
leave it empty and why. Where a value sits in different files in different
runs, the row's where gives each as an alternative, so a failed run with no
solver output still gives the inputs its launch record holds.

Only these drafted rows are not fields of their own, and are merged or dropped:

- a copy of a value another row reads, such as a fragment's value repeated in
  the run's rollup, or a step's value repeated in its segment's: one row, with
  the copy as an alternative where some runs lack the first;
- the entries of a per-qubit, per-gate or per-step map or list: one row with a
  reduce, such as the median over the device or the sum over the steps;
- a key that is empty, `{}`, `[]` or null, in every run that holds it: no row,
  since no run gives it a value;
- a run's raw arrays, such as its solution vectors: no row, and the Structure
  section names them;
- a run's package inventory: rows for the Python version, the solver's own
  packages and the libraries its results depend on, such as qiskit and its
  runtime, and the Structure section says where the inventory sits;
- the bookkeeping of the tools that wrote the metadata: `_source` keys, file
  listings, the paths of the run's own folders and environment, command lines
  that restate the launch settings other rows read, flags that only change
  what the solver shows on screen, and the text a step printed, its captured
  stdout and stderr.

What a tool measures or records about the run is a field, not bookkeeping: the
sweep's own overhead times, the outcome of a post-processing step, who
harvested a run and when. So is who ran the run and where: its user and host
have rows wherever a run records them.

A value the same in every run is still a field, as is one the writing tool
hard-codes for every run, such as a harvester's `converged` of true: its row
reads it from the data, so the check confirms it, rather than stating it with
`= <value>`, and the meaning says the tool writes it.

A row reads a value the run names. A reduce gives one value per run for a named
list or map, but a card adds no field its runs do not name: one named value has
one row, not a second row with another reduce.

### Units

`unit` is for people; UCUM is the machine code, and UCUM is case-sensitive. A
UCUM annotation in braces, such as `{qubit}`, adds no meaning: it stands for the
unit 1, so a count gets a readable code that still means 1.

| kind of value | unit | UCUM | type |
|---|---|---|---|
| counts | `qubits`, `count`, `layers` | `{qubit}`, `{gate}` (two-qubit gates), `{op}` (total gates), `{layer}`, `{shot}` | `integer`, or `number` for a median or mean |
| probabilities, fractions, relative errors, condition numbers | `none` | `1` | `number` |
| seconds, microseconds | `s`, `us` | `s`, `us` | `number` |
| timestamps (`*_utc`) | `none` | | `datetime`, and the meaning says "UTC, ISO 8601" |
| ids, versions, labels, git SHAs | `none` | | `string` |
| true or false | `none` | | `boolean` |
| small integer codes (`optimization_level`, `seed_transpiler`) | `none` | `1` | `integer`, with any range in the meaning |

A data repo that uses metautil's metadata categories
([experiment_metadata_schema.md](experiment_metadata_schema.md)) has its where
cells point into its `q8020_<section>` files, and names that schema in
`conforms_to`. Each card keeps its own field names. Deciding which fields of two
cards mean the same, and converting units or labels between them, is the job of
the app that reads the values; neither the registry nor the data repo carries
conversion code.

## Runs and where

### Runs

`runs` says which paths are runs, by `marker` or `files`, not both:

| field | content |
|---|---|
| `marker` | globs; each matching path marks a run, its parent folder |
| `files` | globs; each matching file is a run |
| `exclude` | optional, a list of globs whose matches are left out |

A repo card's globs are relative to the repo root. A test-set card's are
relative to each folder its `scope` matches; with no `runs` of its own it uses
its repo card's, inside its scope. Each scope matches at least one folder.

### Globs

`*`, `?` and `[...]` match within one name; `**` matches zero or more folders.

### Which card a run belongs to

A run belongs to the test-set card whose scope matches it most closely: of the
cards that find it, the one whose scope folder holding it is deepest. Two that
match it alike are an error. A run no test-set card finds is its repo card's. A
repo card's runs include those of its test-set cards.

### Where

A where cell is one or more alternatives, separated by `; ` and tried in order;
a run's value is the first an alternative finds, and is empty where none finds
one. An alternative is `[<file glob> ]<locator>[ (<reduce>)]`:

| piece | content |
|---|---|
| file glob | relative to the run's folder; left out when the run is a file, which is then read itself, and a marker run then finds nothing |
| locator | for JSON, a JSONPath in the subset `$`, `.name`, `['name']`, `[n]` and `[*]`; for CSV, `column <name>`, optionally `where <k>=<v>,...` to keep only rows whose column `k` holds `v` |
| reduce | `first`, the default, or `count`, `sum`, `min`, `max` or `median`, over every value found |

- Several matching files are read in sorted path order, and their values pooled
  before reducing.
- `sum`, `min`, `max` and `median` use the numbers found. `median` of an even
  count is the mean of the two middle values.
- `count` gives 0 when a file was read and nothing matched, and finds nothing
  when no file was read.
- A CSV header name is matched without its surrounding spaces.
- A file that will not parse finds nothing, with a warning naming it.

## The check record

`q8020-reg check --data --record` writes `checks/<repo id>.yaml`, in the
registry's `checks/` folder, for each data repo card it checks, in block-style
YAML. It is the registry's
evidence of a check that CI, which cannot reach private data, cannot make, and
the one place for when the cards were checked and how many runs they find: a
data card states no `verified` and no `stats`.

```yaml
checked_utc: '2026-12-26T00:46:38Z'
data:
  url: https://github.com/QCFD-Lab/qlbm-hardware
  ref: eabe6bbdabc444662b6ba865d562aa9f1d99e8d7
  commit: eabe6bbdabc444662b6ba865d562aa9f1d99e8d7
  reached: true
runs: 164
cards:
  qcfd-lab-qlbm-hardware:
    sha256: 51ef4426d5593f240cd7e604e7cd09b5f36b26c70258d3908b32bab7a3aba354
```

| key | content |
|---|---|
| `checked_utc` | when the check ran, UTC, ISO 8601, to the second |
| `data` | `url` and `ref` as the card gives them; then `commit`, the full commit of the data checked, or null for a named folder that is not a git checkout, and `reached: true`; or `reached: false` and the `reason` |
| `runs` | the repo's runs in all; only when reached |
| `cards` | per card key, the repo card's and each test-set card's: `sha256`, of the card file's bytes |

It holds nothing more; `extract --summary` gives the runs per card and field. A
check that cannot reach the data overwrites the record with `reached: false`.

## The q8020-reg command

Installed with metautil's `[registry]` extra, which adds `pyyaml` and
`jsonschema`, as [Adding a source](#adding-a-source) shows.

```
q8020-reg check [DIR] [--data [ENTRY=PATH ...]] [--record]
q8020-reg migrate [DIR]
q8020-reg write [DIR]
q8020-reg terms CARD [--registry DIR] [--json]
q8020-reg extract CARD --data PATH [--registry DIR] [--json | --summary [--unannounced]]
q8020-reg new-card --data PATH|URL [--ref REF] [--scope GLOB ...] [--exclude GLOB ...]
                   [--runs-marker GLOB ... | --runs-files GLOB ...]
                   (--entry ID | --test-set REPO/ID) [--registry DIR] [--out FILE]
```

`python -m q8020_cfd_metautil.result_reg` runs the same command. `DIR` is the
registry's root, `.` by default. `CARD` is a card key, with or without the
registry id in front. `PATH` is the root of a local checkout of the repo card's
`url`.

### check

Prints its `DATA` and `NOTE` lines, then an `ERROR` or `WARN` line for each
finding ([Checks](#checks)), then one line with the outcome, `OK` or `FAIL`, the
spec version, and the counts of repo cards and test-set cards checked, errors
and warnings.

Without `--data`, on a 0.6 registry, it reads each data repo card's check
record, as CI does:

```
DATA <entry>: checked <utc> at <sha7>, <n> runs
DATA <entry>: checked <utc> at no git commit, <n> runs
DATA <entry>: checked <utc>, data not reachable (<reason>)
WARN <entry>: no check record
WARN <card>: data check stale, card changed since <utc>
WARN <card>: data check stale, card added since <utc>
WARN <entry>: data check stale, card <key> removed since <utc>
WARN checks/<id>.yaml: no data entry <id>
WARN entries/<id>.check.yaml: a check record belongs in checks/<id>.yaml
```

A record it cannot read is an `ERROR`.

With `--data`, it checks the cards of each repo card of kind `data` against its
runs. `--data ENTRY=PATH` names a local checkout for a repo card, and may be
given once per repo card; any other is cloned shallow from its `url` at its
`ref`, without Git LFS content, into a temp folder removed afterwards. Nothing
is written into a named checkout. It prints a `DATA` line per repo card checked,
with the commit, and instead, where its data cannot be reached, which is no
error:

```
NOTE <entry>: data not reachable (<reason>); fields not checked against the data
```

A row that none of its card's runs gives a value for, counted as
`extract --summary` counts it, is an error:

```
ERROR entries/<card file>: fields/<field>: no run of <card> gives it a value (0/<n> runs)
```

A named checkout that is not there is an error; the resolver's warnings, such as
a file that will not parse, are `WARN` lines. `--record` writes each checked
repo card's [check record](#the-check-record), and needs `--data`. `--data`
reads a 0.6 registry only.

### migrate

Moves a 0.5 registry to 0.6 in place, then checks it, check records aside:

- each card in `entries/<id>/` becomes a complete test-set card: its Fields
  table gets a row for every field its runs had, its own and those it
  inherited, with the meaning, unit, UCUM code and type the 0.5 vocabulary gave,
  and none that was absent; its `part` key becomes `test_set: "0.6"`, first in
  the front matter, `parent` goes, and a runs rule it took from its `parent`
  card is written on it;
- a repo card with test-set cards loses its fields and its `## Terms` section;
  one without gets a table of its located terms;
- a `## Terms` section left becomes `## Fields`, the table first and its prose
  after;
- `terms` and `absent` go from every card, `verified` and `stats` from each data
  card, and the registry card's `## Vocabulary` section, `vocabulary.md` and
  each sentence that links into it go; `registry` becomes `"0.6"`;
- a term's `qudt`, `uri` and `exact_match` have no column and are dropped.

Everything else is kept, line for line. It prints `migrated: <file>` and
`deleted: <file>` for each file it changed. Nothing is written unless the
result, read back as 0.6, gives each test-set card, and each repo card without
test-set cards, the same field names, meanings, units, UCUM codes, types, fixed
values, where and runs rule as at 0.5. It refuses a registry at another spec, a
0.5 registry with any check error, or one with a repo card of kind `both` or
with `registry_path`, exiting 1; a 0.6 registry it leaves as it is, printing
`unchanged: registry.md is at spec 0.6`.

### write

Up to spec 0.5, rewrites the generated `vocabulary.md`, or for 0.3 the glossary
block in `registry.md`, then checks as `check` without `--data` does. A 0.6
registry has no generated file: it prints `unchanged: spec 0.6 generates no
file` and checks.

### terms

Prints one line per row of the card's [Fields](#fields) table, with these
fields, tab-separated:

```
field  meaning  unit  ucum  type  where  card
```

`card` is the card's key. With `--json` it prints
one JSON array of objects with the same keys, `ucum` being `null` where there is
none. On a 0.5 card it lists the terms the card locates, by the same keys, so a
card's fields can be compared across `migrate`.

### extract

Prints one row per run of the card, sorted by `run`, with the values of the
card the run belongs to. The value names are the card's fields, in `terms`
order; on a repo card with test-set cards, each test-set card's fields in card
order, each name once.

- CSV by default: UTF-8, RFC 4180 quoting, header `run,card,<value names>`.
  `run` is the run's path relative to `PATH`, in POSIX form: a folder for a
  marker run, a file for a file run. `card` is the key of the card the run
  belongs to. An empty cell means no value was found, or that the run's card
  has no such field. Floats are written by
  Python's `repr`, booleans as `true` and `false`, lists and objects as JSON.
- `--json`: one object per line, `{"run": ..., "card": ..., "values": {...}}`,
  each value as found and `null` where none was.

`--summary` prints, for the card and, on a repo card, each of its test-set
cards:

```
CARD <key> runs=<n>
  <field> <found>/<n>       the runs of the n in which a value was found
EMPTY <folder>              an immediate subfolder of a test-set card's scope folders that holds no run
```

`--unannounced`, with `--summary`, then prints each place in the card's runs
where some run holds a value that no row of the run's card reads, with the runs
holding one; a row reads a place when its
JSONPath selects it or a node above it:

```
UNANNOUNCED <card> <where> <runs>/<n>
```

### new-card

Writes a draft card, a repo card with `--entry ID` or a test-set card with
`--test-set REPO/ID`, and prints
`wrote <file>: <n> runs (<rule>), <m> rows to complete`. It never overwrites a
file. The draft goes to `--out`; else into the registry's `entries/` with
`--registry`; else `./<id>.md`.

- `--data` is a local checkout, read as it stands, or a repo URL, fetched shallow
  at `--ref` without Git LFS content into a temp folder removed afterwards. With
  a checkout, `--ref` must be its HEAD.
- The front matter holds `url`, from the URL or the checkout's `origin`, as
  `https` with no credentials; `ref`, a commit in full, a branch or tag as given;
  `formats`; the runs rule; on a test-set card, `test_set: "0.6"` first, and
  `scope`. `title`, `access`, `license`,
  `description` and `contact` are commented-out `TODO` lines, and each body
  section holds `TODO`.
- `--scope` names the folders the runs are in, from the repo root; `--exclude`
  leaves paths out, from the repo root for a repo card, from the scope folders
  for a test-set card. `--runs-marker` or `--runs-files` gives the runs rule. Without them it
  is detected: a metautil rollup, `q8020_metadata_*.json`, marks a run; else,
  JSON files then CSV, the files right in the scope folders are runs, else a
  name found once in each of several folders marks one, else the files of the
  most common folder are runs.
- A field is a JSON leaf where some run holds a value other than null, with the
  items of a list and the values of a number-keyed map as `[*]`, or a CSV column
  with a non-empty cell. A metautil run is read from its rollup, and the
  fragments the rollup holds are skipped. Each field gets one row: its name the
  fewest trailing keys that are unique, list items ending `_items`; its where;
  its inferred type; and `TODO` for its meaning and unit, and its UCUM code where
  the type takes one. A comment below the table gives each row's runs, as
  `extract --summary` counts them. The draft lists every field of its runs,
  whatever other cards hold.
- With `--registry`, a 0.6 registry, a test-set card's runs are those its
  siblings' scopes do not match more closely.

### Exit status

`terms`, `extract` and `new-card` print their warnings on stderr, as `WARN`
lines: a file that will not parse, a scope that matches no folder, and a data
checkout at another commit than the card's `ref`, when `ref` is a commit.

| status | meaning |
|---|---|
| 0 | done, with no error |
| 1 | for `check`, `migrate` and `write`, any error; for `terms` and `extract`, a card error, an unknown card, or two test-set cards matching one run alike; for `new-card`, a card it cannot draft or a file already there |
| 2 | a usage error, such as `--record` without `--data`, `--unannounced` without `--summary`, or `--data` naming no data repo card; or the `[registry]` extra missing |

**Python.** `q8020_cfd_metautil.result_reg.resolve` gives the same results to an
app: `card_fields(tree, card)`, `find_runs(tree, card, data)`,
`extract(tree, card, data)` and `summarize(tree, card, data)`, where `tree` is
`q8020_cfd_metautil.result_reg.cards.load_tree(root)`.

## Checks

`q8020-reg check` is generic: it knows the card kinds and each spec version's
schemas, which ship with metautil, and takes everything else from the cards.
Each rule it checks is stated once, in the section the table links; a card that
breaks it gets the line shown.

| rule | prints |
|---|---|
| [Cards](#cards) | `ERROR`, with its line |
| [Front matter](#front-matter), and [Shapes](#shapes) | `ERROR` |
| [Layout](#layout) | `ERROR` |
| [Links](#links) | `ERROR` |
| [Section order](#section-order) | `ERROR` |
| [Fields](#fields) | `ERROR`, naming the card and the field |
| [Cards](#cards): no `## Fields` on a repo card with test-set cards | `ERROR` |
| [Spec versions](#spec-versions): no `terms`, `absent`, `part` or `parent` on any card, no `kind` `both` or `registry_path`, no `vocabulary.md` | `ERROR` |
| [Spec versions](#spec-versions): no `verified` or `stats` on a data card | `ERROR` |
| [Spec versions](#spec-versions): `contents` and `layout` retired | `ERROR` |
| [Holder-stated facts](#holder-stated-facts): `license: none-stated` | `WARN` |
| [No restated values](#no-restated-values) | `WARN` |
| a row no run gives a value for, with `--data` ([check](#check)) | `ERROR` |
| a missing or stale [check record](#the-check-record), without `--data` | `WARN` |

### CI

A registry's CI installs metautil with the command in
[Adding a source](#adding-a-source), then runs `q8020-reg check .`, on every push
and pull request. It installs from `main`, unpinned, so every registry is checked
by the current validator, and no registry keeps a copy of the schemas. CI does
not reach the data; it reads the check records.

## Spec versions

The registry card's `registry` selects the rules:

| `registry` | checked by |
|---|---|
| `"0.1"`, `"0.2"`, `"0.3"` | 0.3's schemas and checks as errors; what 0.4 asks for more as warnings |
| `"0.4"` | 0.4's |
| `"0.5"` | 0.5's |
| `"0.6"` | 0.6's, this doc's |

Any other value is unknown, and the registry is checked as 0.6. Every card of a
0.6 registry is checked as 0.6. Under a 0.4 or 0.5 registry, a card that says
`part: "0.3"` or `"0.4"` is checked by that spec's rules, with a warning.
The rules up to 0.5 are those of
[this doc at 0.5](https://github.com/Q8020-CFD/q8020-cfd-metautil/blob/671cae6c3734c515f32896667877922d4f7ec56d/docs/result-registry.md);
the tools read 0.5 only to migrate it.

**0.6, from 0.5,** made by [`q8020-reg migrate`](#migrate):

- each data card states every field of its runs in its own [Fields](#fields)
  table, which replaces `terms`, `absent` and the `## Terms` section; no card
  inherits a field;
- a card in `entries/<id>/` is a test-set card, which begins
  `test_set: "0.6"`, not `part`, and has no `parent`; a run belongs to the
  test-set card whose scope matches it most closely;
- cards live only in a registry repo: `kind` is `data` or `registry`, and
  `both` and `registry_path` go;
- the registry holds no fields: the registry card has no `terms` and no
  `## Vocabulary` section, and `vocabulary.md`, its field sets and term URIs go,
  with the field-set link in each body;
- a data repo's cards are checked against its data, and the result kept in its
  [check record](#the-check-record), which `check` reads;
- a data card has no `verified` and no `stats`: the check record says when the
  cards were checked and gives their runs. A repo card of `kind` `registry`
  keeps both.

## Landing pages

GitHub's rendering is the landing page; nothing is generated for the web.

- A source's landing page is its repo card, and a test set's its test-set card, at
  `<reg>/blob/main/entries/...`, where `<reg>` is the registry card's `url`.
- A registry's landing page is its repo root, where GitHub shows `README.md`. The
  README says what the registry is and links `registry.md` and `entries/`. It
  never lists the sources, so adding one never touches it.
- There is no README per source: it would repeat the card.
- A data repo the registry's keepers also hold gets, as the holder's own edits,
  a `LICENSE`, a `CITATION.cff` (GitHub shows it as "Cite this repository"), and
  one line at the top of its README linking its card.

## FAIR

What 0.6 meets of the FAIR principles, and why where it does not. The front
matter fields are grouped by the letter they serve most.

| principle | in 0.6 |
|---|---|
| F1 globally unique, persistent id | unmet: card keys are GitHub paths, and `doi` waits for DOIs to be minted |
| F2 rich metadata | met |
| F3 metadata names the data's id | met where `ref` pins a tag or commit |
| F4 registered or indexed | unmet: no index lists the cards |
| A1, A1.1 retrievable over an open protocol | met: HTTPS and git |
| A1.2 authentication where needed | met: GitHub tokens and org membership |
| A2 metadata outlives the data | unmet: GitHub makes no preservation promise |
| I1 formal, shared language | partly: YAML under JSON Schemas, and each card's typed Fields table |
| I2 FAIR vocabularies | partly: SPDX, EU access rights, DataCite relations, UCUM |
| I3 qualified references | met: `related`, `kind`, `conforms_to`, and a test-set card's place under its repo card |
| R1 many relevant attributes | met |
| R1.1 clear usage license | met |
| R1.2 detailed provenance | partly: card-level, with the data commit each check record names; run-level provenance is in each run's own metadata, as `conforms_to` names it |
| R1.3 community standards | partly: field names after DataCite, schema.org and DCAT, but the card format is this scheme's own |

## Limits

- A where alternative reads one value. It cannot add values together, map one
  value to another (`sim` to `simulator`), or read a label that exists only in a
  folder's name.
- A run gets one value per field, so a file with one row per variant gives one
  row, chosen by `where`.
- Classical runs have no result kind of their own.
- A field has no URI: a card's rows say what each name means there, and nothing
  says that fields of two cards are the same.
- GitHub's rendered Markdown carries no JSON-LD, no `<head>` links and no custom
  headers, so there is no FAIR Signposting, and dataset harvesters find nothing
  to read. A private registry is readable by its members only. The fields carry
  DataCite, schema.org and DCAT names, so a JSON-LD export can be added later
  without changing a card.
