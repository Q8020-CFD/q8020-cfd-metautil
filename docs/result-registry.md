# Result registries

A result registry is a git repo of cards that describe data held elsewhere. This
doc has two parts. The guide says what a registry is, how to read one, and how
to add a source to one. The reference after it states the format, spec version
0.5: every field, rule and check, each once.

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
- [Terms](#terms)
- [Runs and locators](#runs-and-locators)
- [vocabulary.md](#vocabularymd)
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
  q8020-cfd                          the Q8020-CFD registry, an entry of kind registry
    q8020-cfd-experiments            Q8020-CFD's own runs, in 15 parts
    qcfd-lab-qlbm-hardware           TU Delft QCFD Lab's QLBM resource estimates
```

| word | meaning |
|---|---|
| data repo | a git repo of runs, each run's data and metadata kept together |
| run | one directory or one file holding one run's metadata and outputs |
| card | a Markdown file: machine-readable front matter, then a body for people |
| registry card | `registry.md`: the registry's own card, with its shared terms |
| entry card | one per data repo or registry the registry lists |
| part card | a named set of folders in a data repo whose runs keep their values in their own places, or carry terms of their own |
| term | a named quantity, such as `qubits`, with a definition, unit and datatype |
| vocabulary | the terms a registry defines |
| crosswalk | where each term's value sits in a source's own files, such as `qubits` at `$.logical.num_qubits` |
| field set | the terms that apply to one card's runs, its own and those inherited from the cards above it |

## Reading a card

GitHub renders a card as a page: the front matter as a table at the top, then the
body. The table is for programs. The body is for people and says what the table
cannot: what the data is and why it was made, how to get it, who made it and with
what, and what to watch out for. Body sections have fixed names in a fixed order,
so a question has the same heading on every card.

| to find out | look at |
|---|---|
| what the data is | the Summary section |
| whether you can get it | `access`, and the Access section |
| whether you may reuse it | `license`, and the License and reuse section |
| who made it, and how | the Provenance section, and `generated_by` |
| which quantities its runs carry | the card's link to its field set |
| what to distrust | the Quality and known issues section |

A card's own `terms` show only what that card adds. The registry card defines the
shared terms; entry and part cards say where each value sits in their runs, and a
part inherits what its entry says. So read a card's field set, not its `terms`,
to see every quantity its runs carry. Each card's body links to its field set, a
section of the registry's `vocabulary.md`:

```markdown
### Fields of qcfd-lab-qlbm-hardware

Card: [qcfd-lab-qlbm-hardware](entries/qcfd-lab-qlbm-hardware.md)

- [`case`](#case): located
- [`result_kind`](#result_kind): fixed value `estimate`
```

"located" means the runs carry the value; "fixed value" means every run of the
card has the value shown; "absent" means the card says its runs do not carry the
term. Each term links to its heading, which gives its definition, unit, UCUM
code, datatype and the card that defines it.

## From QC4PDE to a data set's fields

On GitHub, by links and folder listings alone:

1. At the QC4PDE registry's root, open `entries/`, then `q8020-cfd.md`. Its `url`
   is the Q8020-CFD registry.
2. At the Q8020-CFD registry's root, the README links `registry.md`,
   `vocabulary.md` and `entries/`.
3. In `entries/`, `qcfd-lab-qlbm-hardware.md` is the Delft data. Its body links
   to its field set, "Fields of qcfd-lab-qlbm-hardware".
4. The folder `entries/q8020-cfd-experiments/` holds the experiments repo's part
   cards: HHL runs in `fvm-hhl-ibm-pubs.md`, Cole-Hopf runs on IBM hardware in
   `burgers-hardware.md`. Each links to its own field set.
5. From a field set, each term links to its definition.

## Getting the values

`q8020-reg terms` lists a card's field set. `q8020-reg extract` reads a local
checkout of the card's data repo and writes one row per run, with one column per
term. Neither needs the network, and neither writes to the data.

Clone the registry and the data repo side by side, check the data out at the
commit the card's `ref` names, and work from the registry's root:

```
git clone https://github.com/QCFD-Lab/qlbm-hardware ../qlbm-hardware
git -C ../qlbm-hardware checkout eabe6bb
```

The Delft entry's field set, one line per term:

```
q8020-reg terms qcfd-lab-qlbm-hardware
```

Its 164 runs as CSV, with `--json` for one JSON object per run instead:

```
q8020-reg extract qcfd-lab-qlbm-hardware --data ../qlbm-hardware
```

```
run,card,case,code_family,result_kind,backend,device_qubits,qubits,two_qubit_gates,...
qlbm-hardware-output/resource-estimates/abqlbm-depth-grid/reports/abqlbm_16x16__hypo...
```

How many runs carry each term:

```
q8020-reg extract qcfd-lab-qlbm-hardware --data ../qlbm-hardware --summary
```

```
CARD qcfd-lab-qlbm-hardware runs=164
  case 164/164
  code_family 164/164
  ...
```

Each row names the card its run belongs to. The same for one part of the
experiments repo:

```
q8020-reg extract q8020-cfd-experiments/burgers-hardware --data ../q8020-cfd-experiments --summary
```

What to look for in a summary:

- a term found in 0 runs that the card does not declare absent: its locator finds
  nothing, because the runs keep the value elsewhere or do not carry it;
- an `EMPTY` folder: a folder of a part's scope where no run is found, which may
  hold runs the rules miss;
- a `WARN` line on `stats.runs`: the card's count is not what its rules find.

[The q8020-reg command](#the-q8020-reg-command) gives every output line and exit
status.

## Adding a source

A data repo or another registry joins a registry by pull request. You write the
cards. The tools check them against the data, write one file from them, and
check the result. Nothing is written into the data repo.

**What you write by hand**

| what | where | when |
|---|---|---|
| an entry card | `entries/<id>.md` in the registry | always: one per data repo or registry |
| part cards | `entries/<id>/<part id>.md` in the registry | only when parts of a repo keep their values in different places, or carry terms of their own |
| a shared term | `terms` in the registry's `registry.md` | only for a quantity to compare across sources; the registry's maintainers keep these |
| a `LICENSE`, and ideally a `CITATION.cff` | the data repo | by the data's holder, not the registry; the card records what the holder states |

An entry card's front matter names the data (`id`, `kind`, `title`, `url`,
`ref`), says how to get it and reuse it (`access`, `license`, `contact`),
describes it (`description`), and holds the crosswalk: `runs`, saying how to find
the runs, and `terms`, saying where each value sits. Its body answers what the
front matter cannot. [Front matter](#front-matter) lists every field, and
[Body sections](#body-sections) the sections.

**What the tools make**

| step | you run | reads | gives |
|---|---|---|---|
| 1 | `q8020-reg extract <card> --data <checkout> --summary` | the cards, and a local checkout of the data | per card, the runs found and how many carry each term |
| 2 | `q8020-reg write` | every card | `vocabulary.md`, the registry's only generated file; then it checks, as step 3 does |
| 3 | `q8020-reg check` | every card, `README.md` and `vocabulary.md` | `ERROR` and `WARN` lines, and `OK` or `FAIL` |
| 4 | the pull request | | CI runs `q8020-reg check` on every push and pull request |

`vocabulary.md` lists every term under its own heading, and every card's field
set. A card that adds or locates a term changes it, so run step 2 before every
commit, and never edit the file by hand.

**The procedure**

1. Clone the registry, and install the tools:

   ```
   pip install "q8020-cfd-metautil[registry] @ git+https://github.com/Q8020-CFD/q8020-cfd-metautil@main"
   ```

2. Copy an existing entry card to `entries/<id>.md`, and fill it in. Add part
   cards if the repo needs them.
3. Clone the data repo at the card's `ref`, and run step 1. Fix each locator that
   finds nothing; list in `absent` each inherited term the runs do not carry; set
   `stats.runs` to the runs found.
4. Run `q8020-reg write`, and fix what it reports.
5. Commit your cards and `vocabulary.md` together, and open the pull request.

## Layout

```
README.md           the registry's landing page, written by hand
LICENSE             the license of the registry's own content
CITATION.cff        how to cite the registry, optional
registry.md         the registry card, written by hand
vocabulary.md       written by q8020-reg write
entries/<id>.md     one entry card per data repo or registry
entries/<id>/*.md   the part cards of that entry
.github/workflows/  CI that runs q8020-reg check
```

The schemas and the checker ship with metautil, not with each registry. A data
repo that is also a registry has this layout at its root, or at the path its
entry card gives in `registry_path`.

**Card keys.** Within a registry, an entry card's key is its id, and a part
card's is `<entry id>/<part id>`. Across registries, `<registry id>/<entry id>`
names an entry and `<registry id>/<entry id>/<part id>` a part. Ids are unique by
convention, not by any authority.

**Crawling.** A program that reads registries reads `registry.md` and takes the
spec version from its `registry` field; reads `entries/*.md`, and each entry's
parts in `entries/<id>/`; follows each entry of kind `registry` or `both` to its
`url` at its `ref`, and starts again there; skips a registry id it has already
seen; and reports a child it cannot read, then goes on. A registry's visibility
says nothing about its entries': a public registry may list private data.

## Cards

A card is YAML front matter between `---` lines, then a Markdown body. Front
matter keys are flat and named after DataCite, schema.org and DCAT. A key given
twice in one mapping is an error. Keys this doc does not list are allowed and
ignored.

| card | file | DCAT |
|---|---|---|
| registry card | `registry.md` | `dcat:Catalog` |
| entry card | `entries/<id>.md` | a `dcat:CatalogRecord` about a `dcat:Dataset` (`kind: data`) or a `dcat:Catalog` (`kind: registry`) |
| part card | `entries/<entry id>/<part id>.md` | a `dcat:Dataset` that `dcterms:isPartOf` its entry's |

**Versions.** The registry card's `registry` names the spec version, `"0.5"`, and
selects the rules for every card. A part card names its own in `part`; an entry
card has no version field. [Spec versions](#spec-versions) says how older ones
are checked.

**Inheritance.** A part card inherits each field it leaves out from the card
above it: its parent part, or its entry card. Terms flow down the same way, from
the registry card on ([Terms](#terms)). An entry card inherits only terms.

**Shapes.** The values of these shapes are checked wherever a field takes them.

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
| globs | a glob or a list of globs; see [Runs and locators](#runs-and-locators) |

The DataCite relation types: IsCitedBy, Cites, IsSupplementTo, IsSupplementedBy,
IsContinuedBy, Continues, IsDescribedBy, Describes, HasMetadata, IsMetadataFor,
HasVersion, IsVersionOf, IsNewVersionOf, IsPreviousVersionOf, IsPartOf, HasPart,
IsPublishedIn, IsReferencedBy, References, IsDocumentedBy, Documents,
IsCompiledBy, Compiles, IsVariantFormOf, IsOriginalFormOf, IsIdenticalTo,
IsReviewedBy, Reviews, IsDerivedFrom, IsSourceOf, IsRequiredBy, Requires,
IsObsoletedBy, Obsoletes, IsCollectedBy, Collects.

**Values by URI.** Cards keep short values, each standing for a URI that a
reader or an export can expand:

| value | stands for |
|---|---|
| `license` | `https://spdx.org/licenses/<id>.html` |
| `access` | the EU access-right term below |
| `relation` | the DataCite relation type of that name |
| `orcid`, `ror` | `https://orcid.org/<orcid>`, `https://ror.org/<ror>` |
| a term | its URI ([vocabulary.md](#vocabularymd)) |
| `ucum`, `qudt` | the UCUM code; the QUDT unit URI |
| `datatype` | `xsd:integer`, `xsd:double`, `xsd:string`, `xsd:boolean`, `xsd:dateTime` |

`access` stands for a term of
`http://publications.europa.eu/resource/authority/access-right/`: `public` for
`PUBLIC`, anyone can read the data; `restricted` for `RESTRICTED`, available on
request to `contact`; `non-public` for `NON_PUBLIC`, not available.

## Front matter

Cards: R the registry card, E an entry card, P a part card. Fields are grouped by
the FAIR letter they serve most.

**Findable**

| field | cards | required | content | maps to |
|---|---|---|---|---|
| `registry` | R | yes | the spec version, `"0.5"` | |
| `part` | P | yes | the spec version, `"0.5"` | |
| `id` | R E P | yes | an id; on E and P the file name without `.md`; on P unique in its entry | DataCite Identifier (local) |
| `title` | R E P | yes | a name | `schema:name`, `dcterms:title` |
| `kind` | E | yes | `data`, `registry` or `both` | `dcat:Dataset` or `dcat:Catalog` |
| `description` | R E | yes | 50 to 5000 characters of plain text: the abstract a search engine shows | `schema:description`, `dcterms:description` |
| `keywords` | R E P | no | a list of strings | `schema:keywords`, `dcat:keyword` |
| `result_kinds` | E P | no | each kind held, once: `hardware` (run on a quantum device), `simulator` (run on a simulator or emulator, ideal or noisy), `estimate` (nothing run: resource estimates, transpile statistics) | |
| `doi` | R E | no | a doi naming exactly what the card describes, at its `ref` | DataCite Identifier, `schema:identifier` |
| `concept_doi` | R E | no | a doi standing for all versions | DataCite IsVersionOf |
| `identifiers` | R E | no | a list of identifier, such as a Software Heritage SWHID | DataCite AlternateIdentifier |
| `creators` | E | no, recommended | who made the data, not who wrote the card: a list of person | DataCite Creator, `schema:creator` |
| `publisher` | R E | no | an org | DataCite Publisher, `schema:publisher`, `dcterms:publisher` |
| `issued` | E | no | a date: when the holder first released the data | DataCite PublicationYear, `schema:datePublished` |
| `version` | E | no | the holder's version label | `schema:version` |
| `listed` | E P | no | a date: when the card was first filed | CatalogRecord `dcterms:issued` |
| `verified` | E P | no | a date: when the card was last checked against the data | CatalogRecord `dcterms:modified` |

**Accessible**

| field | cards | required | content | maps to |
|---|---|---|---|---|
| `url` | R E | yes | the repo's URL; on R, the registry's own | `dcat:accessURL`, `schema:url` |
| `ref` | E | no, recommended | the tag or commit the card describes, so it describes a fixed object; a branch only for a registry, which moves by design | `schema:version` with `url` |
| `registry_path` | E | no | where a `registry` or `both` repo keeps its registry | |
| `access` | E | yes | `public`, `restricted` or `non-public` ([Cards](#cards)) | `dcterms:accessRights` |
| `contact` | R, and E unless `access` is `public` | yes | a contact | `dcat:contactPoint` |
| `formats` | E P | no | the media types of the run files | `dcat:mediaType`, `schema:encodingFormat` |
| `stats` | E | no | `experiments`, `runs` and `size_bytes`, each an integer of 0 or more, and `counted`, the date they were counted; `runs` is the number of runs the cards' rules find ([Runs and locators](#runs-and-locators)) | `schema:contentSize` |

**Interoperable**

| field | cards | required | content | maps to |
|---|---|---|---|---|
| `conforms_to` | E | no | a URL or a list of URLs: the run metadata convention, such as [experiment_metadata_schema.md](experiment_metadata_schema.md) | `dcterms:conformsTo` |
| `terms` | R E P | no | the vocabulary on R; the crosswalk, and any local terms, on E and P ([Terms](#terms)) | `schema:variableMeasured` |
| `absent` | E P | no | a list of inherited term names the card's runs do not carry ([Terms](#terms)) | |
| `runs` | E P | no | how to find the runs ([Runs and locators](#runs-and-locators)) | |
| `scope` | P | yes | globs, repo-relative, naming the folders the part covers | |
| `parent` | P | no | the id of another part of the same entry; without it, the entry card | `dcterms:isPartOf` |
| `related` | R E P | no | a list of relation | DataCite RelatedIdentifier |

**Reusable**

| field | cards | required | content | maps to |
|---|---|---|---|---|
| `license` | R | yes | the license of the registry's own content: its cards and `vocabulary.md` | `schema:license`, `dcterms:license` |
| `license` | E | yes | the license the data's holder states, or `none-stated` | DataCite Rights |
| `license` | P | no | only where the part's license differs from its entry's | DataCite Rights |
| `rights_holder` | E | no | who holds the copyright, as the holder states it | `dcterms:rightsHolder` |
| `cite_as` | E | no | what the holder asks reusers to cite: a DOI, a URL, or the path of a `CITATION.cff` in the data repo; without it, `doi` | Signposting `cite-as` |
| `generated_by` | E P | no | the software that made the runs, a list of software | DataCite IsCompiledBy |
| `funding` | R E | no | a list of funding | DataCite FundingReference, `schema:funder` |

**Holder-stated facts.** `license`, `creators`, `rights_holder`, `doi` and
`cite_as` are recorded as the data's holder states them. A registry never
assigns, implies or defaults a license for data it lists: `license: none-stated`
means the holder states none, and reuse beyond what law allows needs the holder's
permission.

## Body sections

A body may start with one `# Title` line. After it, every level-2 heading must
come from the card kind's list, in the list's order, each at most once; level 3
and below are free. No text may come before the first level-2 section. A
required section with nothing to say holds `None known.`.

| section | R | E | P | what it holds |
|---|---|---|---|---|
| `## Summary` | req | req | req | what the data or registry is, who made it and why, what questions it answers, how it relates to the program |
| `## Membership` | req | | | how a repo or registry joins |
| `## Vocabulary` | req | | | how the registry's terms are meant to be used, linking `vocabulary.md` |
| `## Access` | req | req | | on E, how to get the data: visibility, whom to ask, size, Git LFS, how to clone only what is needed; on R, the registry's own visibility and how to ask for access to its entries |
| `## License and reuse` | req | req | | the holder's license, or that none is stated and what that means; any conditions; how to cite |
| `## Provenance` | | req | opt | who made the data, with what code and versions, how its metadata was captured (written by the code, harvested, groomed by metapatches); who listed the card and whether the holder reviewed it |
| `## Structure` | | opt | opt | the layout in prose: experiments, runs, file formats, where run metadata sits |
| `## Terms` | | opt | opt | how the crosswalk maps the vocabulary here, and why terms are absent |
| `## Quality and known issues` | | opt | opt | runs left out and why, folders that hold no run, disagreements, failures kept, caveats on accuracy |
| `## Related` | | opt | opt | papers, other data sets, other cards, in prose |

The order is the table's, except on R: Summary, Membership, Vocabulary, License
and reuse, Access. Each entry and part card's body links once to its field set in
`vocabulary.md`.

The body is prose for people, and says what the front matter cannot. It does not
restate a front matter value: a license, a ref, a date or a count lives in the
front matter only ([Checks](#checks)).

## Terms

`terms` maps a term name to its fields. A name is lowercase letters, digits and
`_`, starting with a letter, with no hyphen.

| field | content |
|---|---|
| `definition` | what the term means |
| `unit` | its unit for people, or `none` |
| `datatype` | `integer`, `number`, `string`, `boolean` or `datetime` |
| `ucum` | a UCUM unit code, with no whitespace |
| `qudt` | a QUDT unit URI, optional |
| `uri` | a URI replacing the derived one, optional ([vocabulary.md](#vocabularymd)) |
| `exact_match` | URIs of the same term in other vocabularies, SKOS `exactMatch`, optional |
| `value` | one value for every run of the card, or |
| `from` | a list of locators, tried in order ([Runs and locators](#runs-and-locators)) |

**The defining card.** A term is defined on the card that gives it a
`definition`: the registry card for a shared term, an entry or part card for a
term of one case. The defining card gives `definition`, `unit` and `datatype`.
An `integer` or `number` term has a `ucum`. A `string`, `boolean` or `datetime`
term has `unit: none` and no `ucum`.

**R25, one meaning per name.** A card below the defining card gives only `value`
or `from` for the term; a `definition`, `unit`, `datatype`, `ucum`, `qudt` or `uri`
there is an error. A different meaning needs a different name. R25 holds along
one chain of cards: two parts that are not on each other's chain may each define a
local term of the same name, such as `cfl` for two solvers, each with its own URI.

**Inheritance.** Terms flow down from the registry card to each entry, and on
down each part's chain of parents. For each term, the nearest card on the chain
that gives it a `value` or a `from`, or lists it in `absent`, decides it for its
runs; a `value` and a `from` replace each other.

**Absent.** `absent` lists terms a card inherits but whose values its runs do not
carry. A name in it must be located, by `value` or `from`, on the nearest card
above that names it, and not be located on the same card. Its cells are left
empty without trying the inherited locators, and the summary and field set show
it as absent. A card below may locate it again.

**Units.** `unit` is for people; `ucum` is the machine code, and UCUM is
case-sensitive. A UCUM annotation in braces, such as `{qubit}`, adds no meaning:
it stands for the unit 1, so a count gets a readable code that still means 1.

| kind of value | `unit` | `ucum` | `datatype` |
|---|---|---|---|
| counts | `qubits`, `count`, `layers` | `{qubit}`, `{gate}` (two-qubit gates), `{op}` (total gates), `{layer}`, `{shot}` | `integer`, or `number` for a median or mean |
| probabilities, fractions, relative errors, condition numbers | `none` | `1` | `number` |
| seconds, microseconds | `s`, `us` | `s`, `us` | `number` |
| timestamps (`*_utc`) | `none` | | `datetime`, and the definition says "UTC, ISO 8601" |
| ids, versions, labels, git SHAs | `none` | | `string` |
| true or false | `none` | | `boolean` |
| small integer codes (`optimization_level`, `seed_transpiler`) | `none` | `1` | `integer`, with any range in the definition |

`qudt` may add a QUDT unit URI where one fits, such as
`http://qudt.org/vocab/unit/SEC` for seconds.

A data repo that uses metautil's metadata categories
([experiment_metadata_schema.md](experiment_metadata_schema.md)) has its
locators point into its `q8020_<section>` files, and names that schema in
`conforms_to`. Converting units or labels between sources is the job of the app
that reads the values; neither the registry nor the data repo carries conversion
code.

## Runs and locators

**Runs.** `runs` says which paths are runs, by `marker` or `files`, not both:

| field | content |
|---|---|
| `marker` | globs; each matching path marks a run, its parent folder |
| `files` | globs; each matching file is a run |
| `exclude` | optional, a list of globs whose matches are left out |

An entry card's globs are relative to the repo root. A part's are relative to
each folder its `scope` matches, and a part with no `runs` uses the nearest card
above it that has one, inside its own scope. A scope that matches no folder
gives a warning.

**Globs.** `*`, `?` and `[...]` match within one name; `**` matches zero or more
folders.

**Which card a run belongs to.** Each run goes to the deepest part, by `parent`
chain, among the parts that find it; a run no part finds goes to the entry. Two
parts that find one run and are not on each other's chain are an error. A card's
runs are its own and those of every card under it.

**Locators.** A locator says where in a run one value sits:

| field | content |
|---|---|
| `file` | a glob relative to the run's folder; left out when the run is a file, which is then read itself, and a marker run then finds nothing |
| `path` | for JSON, a JSONPath in the subset `$`, `.name`, `['name']`, `[n]` and `[*]` |
| `column`, `where` | for CSV, instead of `path`: a column, and optional `column: value` filters on the rows |
| `reduce` | `first`, the default, or `count`, `sum`, `min`, `max` or `median`, over every value found |

- Several matching files are read in sorted path order, and their values pooled
  before reducing.
- `sum`, `min`, `max` and `median` use the numbers found. `median` of an even
  count is the mean of the two middle values.
- `count` gives 0 when a file was read and nothing matched, and finds nothing
  when no file was read.
- A file that will not parse finds nothing, with a warning naming it.
- A term's value in a run is the first of its locators, in order, that finds one;
  where none does, the value is empty.

## vocabulary.md

`q8020-reg write` writes `vocabulary.md` at the registry root from the cards.
Its first line says so and that it must not be edited.

**Terms.** `## Shared terms` holds one heading per term the registry card
defines, then `## Terms of one card` one per term an entry or part defines, in
card order. Under each heading: the definition; a list of unit, UCUM, datatype,
QUDT, URI and exact matches where given, and the defining card; then "Located
by", the cards that give it a `value` or `from`.

**Term URIs.** Let `<reg>` be the registry card's `url`. A term's URI is its
heading's anchor, unless its `uri` gives another:

| term | heading | URI |
|---|---|---|
| shared term `t` | `### t` | `<reg>/blob/main/vocabulary.md#t` |
| term `t` of entry `e` | `### e: t` | `<reg>/blob/main/vocabulary.md#e-t` |
| term `t` of part `p` of entry `e` | `### e p: t` | `<reg>/blob/main/vocabulary.md#e-p-t` |

GitHub makes an anchor by lowercasing the heading, dropping punctuation other
than `-` and `_`, and turning spaces into `-`. Such a URI is stable while the
repo keeps its name and branch. It is not a persistent identifier, and it
resolves only for those who can read the repo.

**Field sets.** `## Fields by card` holds one section per entry and part card, in
card order: `### Fields of e` or `### Fields of e p`, anchored
`#fields-of-e` or `#fields-of-e-p`. Each gives a link to the card, then one line
per term of its field set, in the order of `q8020-reg terms`, linking the term's
heading and marked `located`, `fixed value <v>` or `absent`.

## The q8020-reg command

Installed with metautil's `[registry]` extra, which adds `pyyaml` and
`jsonschema`, as [Adding a source](#adding-a-source) shows.

```
q8020-reg check [DIR]
q8020-reg write [DIR]
q8020-reg terms CARD [--registry DIR] [--json]
q8020-reg extract CARD --data PATH [--registry DIR] [--json | --summary]
```

`python -m q8020_cfd_metautil.result_reg` runs the same command. `DIR` is the
registry's root, `.` by default. `CARD` is a card key, with or without the
registry id in front. `PATH` is the root of a local checkout of the entry's
`url`.

**check** prints an `ERROR` or `WARN` line for each finding ([Checks](#checks)),
then one line with the outcome, `OK` or `FAIL`, the spec version, and the counts
of entries and parts checked, errors and warnings.

**write** rewrites `vocabulary.md`, and removes a glossary block left in
`registry.md` by spec 0.3; for a 0.3 registry it rewrites that glossary block
instead. It prints what it wrote, then checks as `check` does.

**terms** prints one line per term of the card's field set, in vocabulary order:
the registry card's terms, then local terms by card order. Each line has these
fields, tab-separated:

```
name  definition  unit  ucum  datatype  uri  defined_in  located
```

`located` is `value=<v>`, `from@<card>` or `absent@<card>`, naming the card that
decides the term. With `--json` it prints one JSON array of objects with the same
keys, `ucum` being `null` where there is none.

**extract** prints one row per run of the card, sorted by `run`:

- CSV by default: UTF-8, RFC 4180 quoting, header `run,card,<terms in the order
  of terms>`. `run` is the run's path relative to `PATH`, in POSIX form: a folder
  for a marker run, a file for a file run. `card` is the key of the card the run
  belongs to. An empty cell means no value was found. Floats are written by
  Python's `repr`, booleans as `true` and `false`, lists and objects as JSON.
- `--json`: one object per line, `{"run": ..., "card": ..., "values": {...}}`,
  each value as found and `null` where none was.

**extract --summary** prints, for the card and each card under it:

```
CARD <key> runs=<n>
  <term> <found>/<n>        the runs of the n in which a value was found
  <term> absent
  <term> not-located        the deciding card's from holds no usable locator
EMPTY <folder>              an immediate subfolder of a part's scope folders that holds no run
WARN <key>: stats.runs <declared> != <found> found
```

The `WARN` line comes last, for an entry card whose `stats.runs` differs from
the runs found.

**Warnings and exit status.** `terms` and `extract` print their other warnings
on stderr, as `WARN` lines: a file that will not parse, a scope that matches no
folder, and a data checkout at another commit than the card's `ref`, when `ref`
is a commit.

| status | meaning |
|---|---|
| 0 | done, with no error |
| 1 | for `check` and `write`, any error; for `terms` and `extract`, a card error, an unknown card, or two unrelated parts finding one run |
| 2 | a usage error, or the `[registry]` extra missing |

**Python.** `q8020_cfd_metautil.result_reg.resolve` gives the same results to an
app: `card_terms(tree, card)`, `find_runs(tree, card, data)`,
`extract(tree, card, data)` and `summarize(tree, card, data)`, where `tree` is
`q8020_cfd_metautil.result_reg.cards.load_tree(root)`.

## Checks

`q8020-reg check` is generic: it knows the card kinds and each spec version's
schemas, which ship with metautil, and takes everything else from the cards.

**Errors**

- a card that will not parse, or whose front matter gives a key twice in one
  mapping, with its line;
- a field that breaks its kind's schema: a missing required field, a wrong
  shape, a value outside its list;
- an id that is not its file name, or is not unique; a part folder with no entry
  card; a `parent` that is not a part of the same entry, or a cycle of parents;
- a body heading not in the kind's list, out of order or repeated; a missing or
  empty required section; a level-1 heading after the first line; text before the
  first section;
- a `license` that is not an SPDX expression or `none-stated`;
- a term named but defined neither on the card nor above it; a defining card
  without `unit` or `datatype`; an `integer` or `number` term without `ucum`; a
  `string`, `boolean` or `datetime` term with a `unit` other than `none`, or with
  a `ucum`;
- R25: a card that gives a meaning field of a term defined above it;
- a name in `absent` that no card above locates, that is already absent above, or
  that the same card locates;
- `contents` or `layout`, on any card of a 0.5 registry;
- a `vocabulary.md` that is missing or differs from what `write` makes; a field
  set that cannot be made, because a card's locators cannot be used; a glossary
  block in `registry.md`, or under 0.3 one that is missing or out of date;
- two headings of `vocabulary.md` with the same anchor;
- an unknown spec version in `registry` (the registry is then checked as 0.5);
- a relative link, in a card body, `README.md` or `vocabulary.md`, to a file that
  does not exist, to a path outside the registry, or to a heading that
  `vocabulary.md` does not have. Links with a scheme, such as `https:`, and
  anchors in other files are not followed, and links inside code are not
  checked.

**Warnings**

- `license: none-stated`;
- `contents` or `layout`, under a registry older than 0.5;
- a part card at an older spec than its registry's;
- on a 0.5 card, a body that restates, as a whole word, one of its front matter
  values of 4 characters or more: `license`, `ref`, `doi`, `url`, `listed`,
  `verified`, `issued`, a number under `stats`, or `stats.counted`. Values other
  than `url` and `doi` are not sought inside the body's URLs.

CI runs the check on every push and pull request:

```yaml
      - run: pip install "q8020-cfd-metautil[registry] @ git+https://github.com/Q8020-CFD/q8020-cfd-metautil@main"
      - run: q8020-reg check .
```

It installs metautil from `main`, unpinned, so every registry is checked by the
current validator, and no registry keeps a copy of the schemas.

## Spec versions

The registry card's `registry` selects the rules:

| `registry` | checked by |
|---|---|
| `"0.1"`, `"0.2"`, `"0.3"` | 0.3's schemas and checks as errors; what 0.4 asks for more as warnings |
| `"0.4"` | 0.4's |
| `"0.5"` | 0.5's |

Under a 0.4 or 0.5 registry, a part card that says `part: "0.3"` or `"0.4"` is
checked by that spec's rules, with a warning.

**0.5, from 0.4:**

- `absent` is added;
- `contents` and `layout` are retired: what they said goes in the Summary and
  Structure sections;
- `stats.runs` is the number of runs the cards' rules find;
- `vocabulary.md` gains the field sets, and each card's body links to its own;
- a body that restates a front matter value gets a warning.

**0.4, from 0.3:**

- `vocabulary.md` replaces the glossary block in `registry.md`;
- R25, the defining-card rules, `datatype` and `ucum` are added; 0.3 let a card
  replace any inherited field of a term;
- body sections are checked;
- a data repo that states no license is recorded as `none-stated`; under 0.3 it
  fell back to the registry card's license.

What 0.3 put in `unit` moves to `datatype`: `UTC, ISO 8601` becomes
`datatype: datetime` with `unit: none`; `none (git SHA)` becomes
`datatype: string`; `none (0 to 3)` becomes `datatype: integer`; and
`none (true or false)` becomes `datatype: boolean`.

## Landing pages

GitHub's rendering is the landing page; nothing is generated for the web.

- A source's landing page is its entry card, and a part's its part card, at
  `<reg>/blob/main/entries/...`.
- A registry's landing page is its repo root, where GitHub shows `README.md`. The
  README says what the registry is and links `registry.md`, `vocabulary.md` and
  `entries/`. It never lists the sources, so adding one never touches it.
- There is no README per source: it would repeat the card.
- A data repo the registry's keepers also hold gets, as the holder's own edits,
  a `LICENSE`, a `CITATION.cff` (GitHub shows it as "Cite this repository"), and
  one line at the top of its README linking its card.

## FAIR

What 0.5 meets of the FAIR principles, and why where it does not. The front
matter fields are grouped by the letter they serve most.

| principle | in 0.5 |
|---|---|
| F1 globally unique, persistent id | unmet: card keys and term URIs are GitHub paths, and `doi` waits for DOIs to be minted |
| F2 rich metadata | met |
| F3 metadata names the data's id | met where `ref` pins a tag or commit |
| F4 registered or indexed | unmet: no index lists the cards |
| A1, A1.1 retrievable over an open protocol | met: HTTPS and git |
| A1.2 authentication where needed | met: GitHub tokens and org membership |
| A2 metadata outlives the data | unmet: GitHub makes no preservation promise |
| I1 formal, shared language | in part: YAML under JSON Schemas, with typed terms |
| I2 FAIR vocabularies | in part: SPDX, EU access rights, DataCite relations, UCUM, term URIs |
| I3 qualified references | met: `related`, `kind`, `parent`, `conforms_to` |
| R1 many relevant attributes | met |
| R1.1 clear usage license | met |
| R1.2 detailed provenance | in part: card-level; run-level provenance is in each run's own metadata, as `conforms_to` names it |
| R1.3 community standards | in part: field names after DataCite, schema.org and DCAT, but the card format is this scheme's own |

## Limits

- A locator reads one field. It cannot add fields together, map one value to
  another (`sim` to `simulator`), or read a label that exists only in a folder's
  name.
- A run gets one value per term, so a file with one row per variant gives one
  row, chosen by `where`.
- An inherited term cannot be narrowed: under R25 a narrower meaning needs a new
  name. It can only be declared absent.
- Classical runs have no result kind of their own.
- GitHub's rendered Markdown carries no JSON-LD, no `<head>` links and no custom
  headers, so there is no FAIR Signposting, and dataset harvesters find nothing
  to read. A private registry is readable by its members only. The fields carry
  DataCite, schema.org and DCAT names, so a JSON-LD export can be added later
  without changing a card.
- `exact_match` is unused, and there is no SKOS export of the vocabulary. A
  w3id.org namespace can later redirect to the term URIs.
