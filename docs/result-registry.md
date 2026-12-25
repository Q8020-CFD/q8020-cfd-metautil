# Result registries

A result registry (result-reg) is a git repo of cards that point to data
repos and to other result registries. It holds no data, and it never alters
the repos it lists: results are results, and a registry may have no write
access to them.

This is the single doc for the scheme, spec version 0.4. Cards written to
0.1, 0.2 and 0.3 stay valid: the checker reads them under 0.3's rules and
warns where 0.4 asks for more. Rule ids such as R7 and R25 are the spec's,
given where a rule is stated.

- [Adding a source](#adding-a-source)
- [1. Concepts](#1-concepts)
- [2. The hierarchy](#2-the-hierarchy)
- [3. FAIR map](#3-fair-map)
- [4. Cards](#4-cards)
- [5. Vocabulary and crosswalk](#5-vocabulary-and-crosswalk)
- [6. Identifiers, licenses and access](#6-identifiers-licenses-and-access)
- [7. Landing pages](#7-landing-pages-r23)
- [8. Provenance](#8-provenance)
- [9. Checking](#9-checking)
- [10. Limits in 0.4](#10-limits-in-04)

## Adding a source

A data repo or another registry joins a registry by pull request. You write
cards by hand. The tools generate one file from them and check the result.
Nothing is written into the data repo.

**What you provide, by hand.**

| what | where | when |
|---|---|---|
| an entry card | `entries/<id>.md` in the registry | always: one per data repo or registry |
| part cards | `entries/<id>/<part id>.md` in the registry | only when parts of a repo keep their values in different places, or have quantities of their own |
| a shared term | `terms` in the registry's `registry.md` | only for a quantity to compare across sources; the registry's maintainers keep these |
| a `LICENSE`, and ideally a `CITATION.cff` | the data repo itself | done by the data's holder, not the registry; the card records what the holder states |

An entry card for data holds:

- **front matter**, required: `id` (equal to the file name), `kind: data`,
  `title`, `url`, `access`, `license` (as the holder states it, an SPDX id,
  or `none-stated`), `description` (50 to 5000 characters), and `contact`
  unless `access` is `public`;
- **the crosswalk**: `runs`, saying how to find the runs, and `terms`. For
  each shared term the source has, give `from` (where the value sits) or
  `value`. For a quantity of its own, define a local term with
  `definition`, `unit`, `datatype` and, for numbers, `ucum` (section 5);
- **body sections**: Summary, Access, License and reuse, and Provenance are
  required; Structure, Terms, Quality and known issues, and Related are
  optional, in that order (section 4.3).

Section 4.2 lists every field, and section 4.5 is a complete example. An
entry for another registry is the same, with `kind: registry` and no
crosswalk.

**What the tools make, and in what order.**

| step | you run | reads | writes |
|---|---|---|---|
| 1 | `q8020-reg write` | every card's front matter | `vocabulary.md`, the registry's only generated file |
| 2 | `q8020-reg check` | every card, and `vocabulary.md` | nothing; it prints `ERROR` and `WARN` lines and exits 1 on any error |
| 3 | open the pull request | | CI runs `q8020-reg check` again |

`vocabulary.md` lists every term under its own heading, whose anchor is the
term's URI. Under each heading it gives the card that defines the term and
the cards that locate it. A new card that locates or defines a term changes
it, so step 1 comes before every commit. Never edit it by hand: `check`
fails when it no longer matches the cards.

**The procedure.**

1. Clone the registry, and install the checker:

   ```
   pip install "q8020-cfd-metautil[registry] @ git+https://github.com/Q8020-CFD/q8020-cfd-metautil@main"
   ```

2. Copy an existing entry card to `entries/<id>.md`, and fill it in.
3. Run `q8020-reg write`, then `q8020-reg check`, and fix what it reports.
4. Commit your cards and the regenerated `vocabulary.md` together, and open
   the pull request.

## 1. Concepts

Data and metadata are separate objects. A data repo holds runs, their data
and their run metadata together. A registry holds cards, which are metadata
only, and points to the data where it lives.

| word | meaning |
|---|---|
| data repo | a git repo of runs, with each run's data and metadata kept together |
| run | one directory or one file holding one run's metadata and outputs; a failed run may hold no results |
| result kind | `hardware` (executed on a quantum device), `simulator` (executed on a simulator or emulator, ideal or noisy) or `estimate` (nothing executed, such as resource estimates and transpile statistics) |
| experiment | an optional directory that groups runs; the data repo decides whether to use one |
| registry | a git repo of cards; a data repo may be a registry too |
| card | a Markdown file: YAML front matter (structured) then a body in fixed sections, as in Hugging Face dataset cards; three kinds: the registry card, entry cards and part cards |
| part | a named set of directories in a data repo, given its own card so its runs can have their own terms |
| term | a named quantity, such as `qubits`, with a definition, unit and datatype |
| vocabulary | the terms a registry defines; FAIR principle I2's word. `vocabulary.md`, generated from the cards, lists each term under its own heading, whose anchor is the term's URI |
| crosswalk | what entry and part cards hold for terms: where each term's value sits in a source's own fields, such as `qubits` from `$.logical.num_qubits` |
| data dictionary | a card's terms once resolved: the variables of its scope, with meanings and units (schema.org `variableMeasured`) |

The YAML key stays `terms`, for the vocabulary on a registry card and the
crosswalk on the cards below it.

**DCAT equivalents.** In W3C DCAT a registry is a `dcat:Catalog`. An entry
card is a `dcat:CatalogRecord` about a `dcat:Dataset` (`kind: data`) or a
`dcat:Catalog` (`kind: registry`). A part card describes a `dcat:Dataset`
that `dcterms:isPartOf` its entry's. The name "registry" is used in
re3data's sense.

### Layout of a registry

```
README.md           static landing page of the registry (section 7)
LICENSE             the license of the registry's own content
CITATION.cff        how to cite the registry, optional
registry.md         the registry's own card, written by hand
vocabulary.md       one heading per term; the only generated file
entries/<id>.md     one card per data repo or registry
entries/<id>/*.md   part cards: parts of that repo, with their own terms
.github/workflows/  CI that runs q8020-reg check (section 9)
```

The schemas and the checker live in metautil, not in each registry (R1,
R11). A data repo that is also a registry has this layout at its root, or at
the path its entry gives as `registry_path`. The registry writes nothing
into a data repo (R9).

## 2. The hierarchy

Every level is the same kind of object: a registry, whose entries are data
repos or further registries.

```
QC4PDE registry (qc4pde/qc4pde-result-reg)
  entry kind: registry -> Q8020-CFD registry (Q8020-CFD/q8020-cfd-result-reg)
    entry kind: data -> q8020-cfd-experiments      15 part cards beside it
    entry kind: data -> QCFD-Lab/qlbm-hardware     pinned commit
  entry kind: registry -> another member's registry, anywhere
```

A registry joins another by an entry card with `kind: registry`. A data repo
joins by an entry card with `kind: data`. A repo that is both gets
`kind: both` and a `registry_path`. Part cards sit beside their entry, in the
registry, so the registry can describe a repo's parts without touching it.

**References (R3).** `<registry id>/<entry id>` names an entry anywhere, and
`<registry id>/<entry id>/<part id>` names a part.

**Crawling.** A crawler, or any app that reads the cards:

1. reads `registry.md`, and takes the spec version from its `registry`;
2. reads `entries/*.md`, and each entry's parts in `entries/<id>/`;
3. follows each `registry` or `both` entry to its repo, at `url` and `ref`,
   and starts again at step 1;
4. skips a registry id it has already seen;
5. reports a child it cannot read, and goes on.

Access is per level. A registry's visibility says nothing about its
entries', and a public registry may list private data.

## 3. FAIR map

Which part of a card serves which FAIR principle. The last column is 0.4's
own reading; section 10 says what stays unmet.

| principle | front matter | body section | in 0.4 |
|---|---|---|---|
| F1 globally unique, persistent id | `id` within `<registry id>/<entry id>`; `doi`, `concept_doi`, `identifiers` when they exist | | unmet: no persistent ids yet |
| F2 rich metadata | `title`, `description`, `keywords`, `creators`, `publisher`, `contents`, `result_kinds`, `issued`, `version` | Summary | met |
| F3 metadata names the data's id | `url` with `ref`, pinned to a tag or commit | | met where `ref` is pinned |
| F4 registered or indexed | | | unmet: no index lists the cards |
| A1 retrievable by id over a standard protocol | `url`, `ref`, `access`, `contact` | Access | met: HTTPS and git |
| A1.1 open, free protocol | `url` | | met |
| A1.2 authentication where needed | `access`, `contact` | Access | met: GitHub tokens and org membership |
| A2 metadata outlives the data | the registry is kept apart from the data (R9) | | unmet: nothing guarantees it |
| I1 formal, shared language | YAML under published JSON Schemas; `formats`; term `datatype`, `ucum` | Structure | in part |
| I2 FAIR vocabularies | `license` (SPDX), `access` (EU access rights), `related` (DataCite), term `uri`, `ucum`, `qudt` | Terms | in part |
| I3 qualified references | `related`, `kind`, `parent`, `conforms_to` | Related | met |
| R1 many accurate, relevant attributes | `terms`, `stats`, `layout`, `formats` | Summary, Structure, Quality and known issues | met |
| R1.1 clear usage license | `license`, `rights_holder`, `cite_as` | License and reuse | met |
| R1.2 detailed provenance | `generated_by`, `creators`, `listed`, `verified`, `conforms_to` | Provenance | in part |
| R1.3 community standards | field names after DataCite, schema.org and DCAT; `conforms_to` | | in part |

## 4. Cards

A card is a Markdown file: YAML front matter between `---` lines, then a
body. The front matter carries the machine-readable fields. Keys are flat
and named after DataCite, schema.org and DCAT. The body carries fixed
sections, so a person or an LLM finds the same answer under the same heading
in every card.

**Versions.** A registry card says `registry: "0.4"`. A part card says
`part: "0.4"`. An entry card carries no version key: it follows its registry
card. A part card under a 0.4 registry may still say `part: "0.3"`, with
warnings.

**Inheritance of fields.** A field a card leaves out it inherits, as terms
do: a part from its entry, an entry from nothing. A part gives `license`
only where its license differs from its entry's.

Keys not listed here are allowed and ignored.

### 4.1 Shapes

| name | shape |
|---|---|
| `id` | lowercase letters, digits and single hyphens, `^[a-z0-9]+(-[a-z0-9]+)*$` |
| date | ISO 8601 `YYYY-MM-DD`; read as a string |
| `doi` | a bare DOI, `^10\.\d{4,9}/\S+$`, with no `https://doi.org/` |
| `license` | `none-stated`, or an SPDX expression: ids from `^[A-Za-z0-9.+\-() ]+$`, joined only by `AND`, `OR` and `WITH` |
| org | a string, or `{name, ror}` with `ror` optional |
| person | `{name, orcid, affiliation, ror}`, all but `name` optional; `orcid` like `0000-0002-1825-0097`, `^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$`; `ror` the bare id, `^0[a-z0-9]{8}$` |
| software | `{name, url, version}`, `version` optional: a tag or commit |
| identifier | `{scheme, value}`, `scheme` one of `swhid`, `handle`, `ark`, `arxiv`, `url` |
| relation | `{relation, id}`: `relation` a DataCite relation type; `id` a DOI, a URL or `<registry id>/<entry id>` |
| funding | `{funder, ror, award}`, `ror` and `award` optional |
| media type | an IANA media type, `^[a-z]+/[a-z0-9.+\-]+$`, such as `application/json` |
| `contact` | an email (optionally `mailto:`) or an `http(s)` URL |

The DataCite relation types (R21): IsCitedBy, Cites, IsSupplementTo,
IsSupplementedBy, IsContinuedBy, Continues, IsDescribedBy, Describes,
HasMetadata, IsMetadataFor, HasVersion, IsVersionOf, IsNewVersionOf,
IsPreviousVersionOf, IsPartOf, HasPart, IsPublishedIn, IsReferencedBy,
References, IsDocumentedBy, Documents, IsCompiledBy, Compiles,
IsVariantFormOf, IsOriginalFormOf, IsIdenticalTo, IsReviewedBy, Reviews,
IsDerivedFrom, IsSourceOf, IsRequiredBy, Requires, IsObsoletedBy, Obsoletes,
IsCollectedBy, Collects. The ones expected most: IsSupplementTo (the paper
the data supports), IsDescribedBy, IsDerivedFrom, IsCompiledBy (the software
that produced it), References, IsPartOf, HasPart, IsNewVersionOf.

### 4.2 Front matter

Cards: R registry card, E entry card, P part card. "New" marks a field new
in 0.4, "changed" one whose rule changed. Fields are grouped by the FAIR
letter they serve most.

**Findable**

| field | cards | required | content | maps to |
|---|---|---|---|---|
| `registry` | R | yes | spec version, `"0.4"` | |
| `part` | P | yes | spec version, `"0.4"` | |
| `id` | R E P | yes | an `id`; on E and P equal to the file name; on P unique in its entry | DataCite Identifier (local) |
| `title` | R E P | yes | name | `schema:name`, `dcterms:title` |
| `kind` | E | yes | `data`, `registry` or `both` | `dcat:Dataset` or `dcat:Catalog` |
| `description` | R E | yes (changed) | 50 to 5000 characters of plain text: what the data is, the abstract a search engine shows | `schema:description`, `dcterms:description` |
| `keywords` | R E P | no | a list of strings | `schema:keywords`, `dcat:keyword` |
| `contents` | R E P | no | what the repo or part holds, in a few sentences | |
| `result_kinds` | E P | no | the result kinds held, each once | |
| `doi` | R E | no (new) | the DOI of exactly what the card describes, at its `ref` (R20) | DataCite Identifier; `schema:identifier` |
| `concept_doi` | R E | no (new) | the DOI that stands for all versions | DataCite IsVersionOf |
| `identifiers` | R E | no (new) | other ids, a list of identifier | DataCite AlternateIdentifier |
| `creators` | E | no, recommended (new) | who made the data, not who wrote the card: a list of person | DataCite Creator; `schema:creator` |
| `publisher` | R E | no (changed) | an org | DataCite Publisher; `schema:publisher`; `dcterms:publisher` |
| `issued` | E | no (new) | date the holder first released the data | DataCite PublicationYear; `schema:datePublished` |
| `version` | E | no (new) | the holder's version label | `schema:version` |
| `listed` | E P | no (new) | date the card was first filed | CatalogRecord `dcterms:issued` |
| `verified` | E P | no (new on P) | date the card was last checked against the data | CatalogRecord `dcterms:modified` |

**Accessible**

| field | cards | required | content | maps to |
|---|---|---|---|---|
| `url` | R E | yes | the repo's URL; on R, the registry repo's | `dcat:accessURL`, `schema:url` |
| `ref` | E | no, recommended (changed) | the tag or commit described, so the card describes a fixed object; a branch only for a registry | `schema:version` alongside `url` |
| `registry_path` | E | no | where a `registry` or `both` repo keeps its registry | |
| `access` | E | yes | `public`, `restricted` (ask `contact`) or `non-public` (section 6.3) | `dcterms:accessRights` |
| `contact` | R, E unless `public` | yes | a `contact` | `dcat:contactPoint` |
| `formats` | E P | no (new) | media types of the run files | `dcat:mediaType`, `schema:encodingFormat` |
| `stats` | E | no | `experiments`, `runs`, `size_bytes`, `counted` (date) | `schema:contentSize` |
| `layout` | E | no | where experiments and runs are, for people | |

**Interoperable**

| field | cards | required | content | maps to |
|---|---|---|---|---|
| `conforms_to` | E | no (changed) | a URL or a list of URLs: the run metadata convention, such as [experiment_metadata_schema.md](experiment_metadata_schema.md) | `dcterms:conformsTo` |
| `terms` | R E P | no | the vocabulary on R, the crosswalk on E and P (section 5) | `schema:variableMeasured` |
| `runs` | E P | no | where the runs are (section 5.3) | |
| `scope` | P | yes | glob or list of globs, repo-relative, naming the directories the part covers | |
| `parent` | P | no | another part of the same entry; otherwise the entry card | `dcterms:isPartOf` |
| `related` | R E P | no (new) | a list of relation | DataCite RelatedIdentifier |

**Reusable**

| field | cards | required | content | maps to |
|---|---|---|---|---|
| `license` | R | yes | the license of the registry's own content (section 6.2) | `schema:license`, `dcterms:license` |
| `license` | E | yes (changed) | the license the data's holder states, or `none-stated` | DataCite Rights |
| `license` | P | no (new) | only where the part's license differs from its entry's | as above |
| `rights_holder` | E | no (new) | who holds the copyright, as the holder states it | `dcterms:rightsHolder` |
| `cite_as` | E | no (new) | what the holder asks reusers to cite: a DOI, a URL, or the path of a `CITATION.cff` in the data repo; defaults to `doi` | Signposting `cite-as` |
| `generated_by` | E P | no (new) | the software that produced the runs, a list of software | DataCite IsCompiledBy |
| `funding` | R E | no (new) | a list of funding | DataCite FundingReference; `schema:funder` |

### 4.3 Body sections (R19)

A body may start with one `# Title` line. After that, its level-2 headings
must come from its card kind's list, in the list's order. Any other level-2
heading is an error. Level 3 and below are free. A required section with
nothing to say holds `None known.`, so its absence is never ambiguous.

| heading | R | E | P | what it holds | FAIR |
|---|---|---|---|---|---|
| `## Summary` | req | req | req | the human description of the data source: what it is, who made it and why, what questions it answers, how it relates to the program | F2, R1 |
| `## Membership` | req | | | how a repo or a registry joins, by pull request or issue | |
| `## Vocabulary` | req | | | a short note on the registry's terms, linking `vocabulary.md` (section 5.5) | I2 |
| `## Access` | req | req | | on E, how to get the data: visibility, whom to ask and how, size, Git LFS, how to clone only what is needed; on R, the registry's own visibility, and how to ask for access to its entries | A1, A1.2 |
| `## License and reuse` | req | req | | the holder's license, or that none is stated and what that means (section 6.2); any conditions; how to cite | R1.1 |
| `## Provenance` | | req | opt | who made the data, with what code and versions, how its metadata was captured (written by the code, harvested, groomed by metapatches), and the card's own provenance: who listed it, when, and whether the holder reviewed it | R1.2 |
| `## Structure` | | opt | opt | the layout in prose: experiments, runs, file formats, where run metadata sits | I1, R1 |
| `## Terms` | | opt | opt | how the crosswalk maps the vocabulary here, and terms that do not apply | I2, R1.3 |
| `## Quality and known issues` | | opt | opt | excluded runs and why, disagreements, failures kept, caveats on accuracy | R1 |
| `## Related` | | opt | opt | papers, other datasets, other cards, in prose; the machine links are in `related` | I3 |

The order, per kind:

- registry: Summary, Membership, Vocabulary, License and reuse, Access;
- entry: Summary, Access, License and reuse, Provenance, Structure, Terms,
  Quality and known issues, Related;
- part: Summary, Provenance, Structure, Terms, Quality and known issues,
  Related.

The entry card's Summary is the human description of the data source. Its
front-matter `description` is the one-paragraph abstract of it.

Write for people and LLMs alike: plain prose under the fixed headings, and
nothing that only a table's layout says.

### 4.4 Example registry card

The Q8020-CFD registry's card, abridged to two of its shared terms.

```markdown
---
registry: "0.4"
id: q8020-cfd
title: Q8020-CFD result registry
url: https://github.com/Q8020-CFD/q8020-cfd-result-reg
publisher: Q8020-CFD
contact: https://github.com/Q8020-CFD/q8020-cfd-result-reg/issues
license: CC0-1.0
description: >-
  Results of the Quantum 80/20 Benchmark for CFD: quantum and classical
  solutions of CFD cases (Euler nozzle, Burgers by Cole-Hopf and
  lattice-Boltzmann) on simulators and quantum hardware.
keywords: [quantum-cfd, benchmark, hhl, cole-hopf, lattice-boltzmann]
related:
  - {relation: IsPartOf, id: https://github.com/qc4pde/qc4pde-result-reg}
terms:
  qubits:
    definition: logical circuit width, before transpilation
    unit: qubits
    datatype: integer
    ucum: "{qubit}"
  run_utc:
    definition: when the run started, UTC, ISO 8601
    unit: none
    datatype: datetime
---

# Q8020-CFD result registry

## Summary

One card per data repo or result registry, in `entries/`, and part cards
for parts of a repo in `entries/<entry id>/`.

## Membership

A data repo or another registry joins by pull request: write its entry
card, run `q8020-reg write` and `q8020-reg check`, and commit the card with
the regenerated `vocabulary.md`. See "Adding a source" in the scheme's doc.

## Vocabulary

These terms hold for every card in this registry. Entry and part cards say
where each term's value sits in their runs, and may define terms of their
own. [vocabulary.md](vocabulary.md) lists them all, one heading each.

## License and reuse

Each data repo's own license governs its data; cards record it as the
holder states it. This registry's cards and vocabulary are CC0-1.0.

## Access

Each entry says whether its data is public, available on request, or not
available. This registry's visibility says nothing about its entries'.
```

### 4.5 Example entry card

The entry for TU Delft QCFD Lab's
[qlbm-hardware](https://github.com/QCFD-Lab/qlbm-hardware), abridged. Its
runs are single JSON reports, and it is data Q8020-CFD does not hold.

```markdown
---
id: qcfd-lab-qlbm-hardware
kind: data
title: QLBM circuits under hardware constraints (TU Delft QCFD Lab)
url: https://github.com/QCFD-Lab/qlbm-hardware
ref: eabe6bbdabc444662b6ba865d562aa9f1d99e8d7
access: public
contact: https://github.com/QCFD-Lab/qlbm-hardware/issues
publisher: QCFD Lab, Delft University of Technology
license: MPL-2.0
result_kinds: [estimate, simulator]
description: >-
  Resource estimates and transpiled-circuit statistics for quantum
  lattice-Boltzmann circuits built with qlbm on D2Q9 lattices from 8x4 to
  32x32, against device models of several quantum hardware families.
formats: [application/json, text/csv]
generated_by:
  - {name: qlbm, url: https://github.com/QCFD-Lab/qlbm}
runs:
  files: qlbm-hardware-output/resource-estimates/*/reports/*.json
  exclude: [qlbm-hardware-output/resource-estimates/v2/**]
terms:
  result_kind: {value: estimate}
  qubits: {from: [{path: $.logical.num_qubits}]}
  two_qubit_gates: {from: [{path: $.transpiled.num_2q_ops}]}
stats: {experiments: 18, runs: 196, size_bytes: 2582165, counted: 2026-12-23}
verified: 2026-12-24
---

# QLBM circuits under hardware constraints

## Summary

Thesis results from TU Delft's QCFD Lab, built on qlbm. It matters to
Q8020-CFD's lattice-Boltzmann line because it says what QLBM circuits cost
on current and announced devices.

## Access

Public on GitHub, 2582165 bytes in all. This card pins the repo's last
commit, made 2026-06-28.

## License and reuse

MPL-2.0, as the repo's own license file states.

## Provenance

Made by the thesis author with qlbm. Q8020-CFD listed it, and its authors
have not reviewed this card.

## Terms

The reports name no vendor apart from the device label and record no
calibration values, shots, run times, code versions or transpiler settings,
so those terms are empty.

## Quality and known issues

The older v2 pipeline is excluded: its values disagree with the rest.
```

### 4.6 Example part card

A part of `q8020-cfd-experiments`, under its `burgers` part, abridged.

```markdown
---
part: "0.4"
id: burgers-hardware
title: Cole-Hopf runs on IBM hardware
parent: burgers
scope: ["results/burgers-ch-lbm/ch_hw*", results/burgers-ch-lbm/ch_smooth_movie_rerun]
result_kinds: [hardware]
terms:
  result_kind: {value: hardware}
  backend:
    from:
      - {file: "q8020_analysis_*.json", path: "$.backend_name"}
  two_qubit_gates:
    from:
      - file: "q8020_analysis_*.json"
        path: "$.per_step_metrics[*].transpile.after.gate_counts.cz"
        reduce: median
---

# Cole-Hopf runs on IBM hardware

## Summary

Cole-Hopf circuit sweeps on IBM devices, August and September 2026.

## Terms

Counts are those of the ISA circuits submitted, transpiled to the device at
optimization level 3, median over steps; CZ is the devices' only two-qubit
gate.
```

## 5. Vocabulary and crosswalk

### 5.1 Terms

`terms` maps a term name (lowercase letters, digits and `_`, starting with a
letter; no hyphens) to the fields below. For a data repo that uses this
repo's metadata categories
([experiment_metadata_schema.md](experiment_metadata_schema.md)), the
locators point into its `q8020_<section>` fragments, and its entry names
that schema in `conforms_to`.

| field | content |
|---|---|
| `definition` | what the term means |
| `unit` | its unit for people, or `none` (section 5.6) |
| `datatype` | `integer`, `number`, `string`, `boolean` or `datetime` (new) |
| `ucum` | a UCUM unit code, non-empty, no whitespace (new) |
| `qudt` | optional, a QUDT unit URI (new) |
| `uri` | optional, overrides the derived URI (section 5.5) (new) |
| `exact_match` | optional, a list of URIs of the same term in another vocabulary, SKOS `exactMatch`; unused for now (new) |
| `value` | one value for every run in the card's scope, or |
| `from` | a list of locators, tried in order; the first that finds a value wins |

### 5.2 Locators

A locator says where a run's value is:

| field | content |
|---|---|
| `file` | glob, relative to the run directory; leave it out when the run is a file |
| `path` | for JSON, a JSONPath (RFC 9535); tools may support only `$`, `.name`, `['name']`, `[n]` and `[*]` |
| `column`, `where` | for CSV instead: a column, and optional `column: value` filters |
| `reduce` | `first` (default), `count`, `sum`, `min`, `max` or `median`, over every value found |

### 5.3 Runs

`runs` finds the runs:

| field | content |
|---|---|
| `marker` | glob or list of globs; each match marks a run, its parent directory |
| `files` | instead, glob or list of globs; each match is a run |
| `exclude` | globs to leave out |

An entry card's globs are relative to the repo root, and a part's to each
directory its `scope` matches. `**` matches any depth.

### 5.4 Inheritance, defining cards and R25

**Inheritance.** Terms flow down: registry card, then entry card, then each
part down its `parent` chain. A `value` replaces an inherited `from`, and
the reverse. So the registry card defines a term once, and the cards nearer
the data say where each value lives. A part with no `runs` applies the
nearest ancestor's inside its own scope. A run found by several parts
belongs to the deepest of them in the `parent` chain and takes its terms.
Two unrelated parts finding one run is an error.

**The defining card.** A term is defined on the card that gives it a
`definition`: the registry card for shared terms, an entry or part card for
a term of one case. A defining card must give `definition`, `unit` and
`datatype`. It must give `ucum` when `datatype` is `integer` or `number`.
For `string`, `boolean` and `datetime`, `unit` is `none` and there is no
`ucum`.

**R25, one meaning per term name.** A card below the one that defines a
term may give only `value` or `from` for it. Giving `definition`, `unit`,
`datatype`, `ucum`, `qudt` or `uri` there is an error. A different meaning
needs a different name. This keeps a shared term comparable across every
card that uses it. It narrows 0.3, which let a card replace any inherited
field.

**Where terms live.** A registry's shared terms are on its registry card.
Terms that hold for one case only are defined on the entry or part card for
that case. Two unrelated cards may each define a local term of the same
name, such as `cfl` for two solvers; each gets its own URI. The QC4PDE
registry defines no terms for now: it is a collection of independent
catalogs.

**Normalization is the app's job.** A data-handling app, such as a
visualizer, reads the cards, finds the runs and pulls each term with its
locators. Neither the registry nor the data repo carries conversion code.

### 5.5 Term URIs and vocabulary.md (R22)

Let `<reg>` be the registry card's `url`. Each term's URI is a heading
anchor in the registry's `vocabulary.md`, unless its `uri` overrides it:

| term | URI | heading in `vocabulary.md` |
|---|---|---|
| shared term `t` | `<reg>/blob/main/vocabulary.md#t` | `### t` |
| term `t` of entry `e` | `<reg>/blob/main/vocabulary.md#e-t` | `### e: t` |
| term `t` of part `p` of entry `e` | `<reg>/blob/main/vocabulary.md#e-p-t` | `### e p: t` |

GitHub lowercases a heading, drops the `:`, and turns spaces into `-`. Term
names have no hyphens, so a local anchor never equals a shared one. The
checker reports any two anchors that collide. So
`https://github.com/Q8020-CFD/q8020-cfd-result-reg/blob/main/vocabulary.md#qubits`
names the Q8020-CFD term `qubits`. Such a URI is stable while the repo keeps
its name and branch, but it is not a persistent identifier, and it resolves
only for those who can read the repo.

`q8020-reg write` writes one file from the cards: `vocabulary.md`.
`registry.md` is written by hand only. A 0.3 glossary block left in it is an
error under 0.4, and `write` removes it. A 0.3 registry keeps its glossary
block, which `write` keeps current.

**`vocabulary.md`**, at the registry root. Its first line says it is written
by `q8020-reg write` from the cards and must not be edited. Then
`## Shared terms`, one `### <term>` per shared term in card order, and
`## Terms of one card`, one `### e: t` or `### e p: t` per local term. Under
each heading: the definition as a paragraph; a list of unit, UCUM,
datatype, URI (when overridden) and the card it is defined in; and a list
"Located by", naming the cards that give `value` or `from` for it. For
example:

```markdown
### qubits

logical circuit width, before transpilation

- unit: qubits
- UCUM: {qubit}
- datatype: integer
- defined in: q8020-cfd

Located by:

- qcfd-lab-qlbm-hardware
- q8020-cfd-experiments/burgers-hardware
```

The checker fails when `vocabulary.md` is out of date.

### 5.6 Units

`unit` is for people. `ucum` is the machine code, and UCUM is
case-sensitive. A UCUM annotation in braces, such as `{qubit}`, adds no
meaning: a bare one stands for the unit 1. So counts get a readable code
that still means 1.

| kind of value | `unit` | `ucum` | `datatype` |
|---|---|---|---|
| counts | `qubits`, `count`, `layers` | `{qubit}`, `{gate}` (two-qubit gates), `{op}` (total gates), `{layer}`, `{shot}` | `integer`, or `number` for a median or mean |
| probabilities, fractions, relative errors, condition numbers | `none` | `1` | `number` |
| seconds, microseconds | `s`, `us` | `s`, `us` | `number` |
| timestamps (`*_utc`) | `none` | none | `datetime`; the definition keeps "UTC, ISO 8601" |
| ids, versions, labels, git SHA | `none` | none | `string` |
| true or false | `none` | none | `boolean` |
| small integer codes (`optimization_level`, `seed_transpiler`) | `none` | `1` | `integer`; any range in the definition |

What 0.3 put in `unit` moves: a timestamp has a type, not a unit, so
`UTC, ISO 8601` becomes `datatype: datetime` with `unit: none`;
`none (git SHA)` becomes `datatype: string`; `none (0 to 3)` becomes
`datatype: integer`; `none (true or false)` becomes `datatype: boolean`.

`qudt` may add a QUDT unit URI where one fits, such as
`http://qudt.org/vocab/unit/SEC` for seconds.

## 6. Identifiers, licenses and access

### 6.1 Identifiers (R20)

- `id` is local. `<registry id>/<entry id>` is unique by convention, not by
  any authority.
- `doi`, given only when one exists, names exactly what the card describes,
  at its `ref`. A card never gives a DOI the holder did not mint.
  `concept_doi` names all versions. Write both bare:
  `10.5281/zenodo.NNNNNNN`.
- `identifiers` carries others, such as a Software Heritage SWHID for a
  public code repo.
- `ref` should pin a tag or commit for data, so the card describes a fixed
  object. A branch is right only for a registry, which moves by design.
- No registry mints DOIs in 0.4. Zenodo lists no fee for a record, and
  registers its DOIs with DataCite; a record holds at most 100 files and
  50 GB.

### 6.2 Licenses (R7, R24)

**R7.** A card records the license the data's holder states, as an SPDX
expression, or `none-stated` when the holder states none. A registry never
assigns, implies or defaults a license for data it lists. The registry
card's `license` covers only the registry's own content: its cards, its
vocabulary and the pages generated from them. A card whose license is
`none-stated` says in its License and reuse section that no license is
stated, that reuse beyond what law allows needs the holder's permission, and
whom to ask.

This replaces 0.3's rule, under which a data repo stating no license fell
back to the registry card's license. A registry cannot license data it does
not own.

**R24, holder-stated facts.** License, creators, rights holder, DOI and
citation are recorded as the data's holder states them. A card for data the
registry's keepers do not hold says, in its Provenance section, whether the
holder has reviewed it.

An SPDX id stands for `https://spdx.org/licenses/<id>.html`. The checker
warns on `license: none-stated`.

The Q8020-CFD repos, for example:

| repo | kind | license |
|---|---|---|
| q8020-cfd-experiments | data | CC-BY-4.0 |
| q8020-cfd-result-reg | metadata: cards and vocabulary | CC0-1.0 |
| q8020-cfd-metautil | code | Apache-2.0 |

Each holds its license as a verbatim `LICENSE` file, the form GitHub's
license detection recognizes, and a `CITATION.cff`.

### 6.3 Access

`access` stands for a term of the EU access-right vocabulary,
`http://publications.europa.eu/resource/authority/access-right/`:

| `access` | stands for | meaning |
|---|---|---|
| `public` | `PUBLIC` | anyone can read the data |
| `restricted` | `RESTRICTED` | available on request: ask `contact` |
| `non-public` | `NON_PUBLIC` | not available |

A registry's visibility says nothing about its entries'. A public registry
may list private data, and its card says how to ask for access.

### 6.4 Other values by URI

Cards keep short values. Each stands for a URI, so any reader, or a later
export, can expand it:

| value | stands for |
|---|---|
| `license` | `https://spdx.org/licenses/<id>.html` |
| `access` | the EU access-right URIs above |
| `related.relation` | the DataCite relation type of that name |
| `orcid`, `ror` | `https://orcid.org/<orcid>`, `https://ror.org/<ror>` |
| `result_kinds` | the registry's vocabulary, like any term |
| a term | its URI (section 5.5) |
| `ucum`, `qudt` | the UCUM code; the QUDT unit URI |
| `datatype` | an XML Schema type: `xsd:integer`, `xsd:double`, `xsd:string`, `xsd:boolean`, `xsd:dateTime` |

## 7. Landing pages (R23)

GitHub's own rendering is the landing page. Nothing is generated for the web
in 0.4.

- **A source's landing page is its entry card,** as GitHub renders it at
  `<reg>/blob/main/entries/<id>.md`. GitHub shows the front matter as a
  table above the body, so the page shows the machine fields first, then
  the fixed sections. A part card is the landing page of its part.
- **A registry's landing page is its repo root,** where GitHub shows
  `README.md`. The README is static. It says what the registry is and links
  to `registry.md`, `vocabulary.md` and `entries/`. It never lists the
  sources, so adding one never touches it.
- **No README per source.** It would repeat the card.
- **A data repo the registry's keepers hold** is first reached through its
  own README. As the data's holder, they give it a `LICENSE`, a
  `CITATION.cff` (GitHub shows it as "Cite this repository"), and one line
  at the top of the README linking its card. These are the holder's own
  edits; R9 still holds.
- **A third-party data repo** has only its card as a landing page the
  registry controls.

GitHub's rendered Markdown carries no JSON-LD and no `<head>` links, and
GitHub sets no custom headers. So there is no FAIR Signposting, and Google
Dataset Search and DataCite-style harvesters find nothing to read. A private
repo's pages are landing pages for its members only. The card fields carry
DataCite, schema.org and DCAT names (section 4.2), so a JSON-LD export can
be added to metautil later without changing a card.

## 8. Provenance

**Card-level, in 0.4.** `generated_by`, `creators` and the
`## Provenance` section record who made the data and with what. `listed` and
`verified` record when it was catalogued and last checked; DCAT keeps these
apart, as the CatalogRecord. Run-level provenance is in the runs' own
metadata, as `conforms_to` names it: for metautil runs, the sections of
[experiment_metadata_schema.md](experiment_metadata_schema.md), and any
metapatches.

**Run-level RO-Crate, later, as a metautil tool.** Not part of 0.4. When it
is built:

- a metautil command writes, on demand, an `ro-crate-metadata.json` for a
  run directory, conforming to Process Run Crate 0.6
  (`https://w3id.org/ro/wfrun/process/0.6`);
- the run becomes a `CreateAction` built from metautil's sections; a
  harvested run gets a second `CreateAction` for the harvest, which
  separates the executing host from the harvesting one;
- RO-Crate's published mapping to W3C PROV means no separate PROV output is
  needed;
- an entry whose runs carry crates adds the profile URI to `conforms_to`.

## 9. Checking

metautil holds the one checker for every registry (R11). It is generic: it
knows the card kinds and the schemas of each spec version, which ship with
it, and takes everything else from the cards. Nothing in it names a
registry, an entry or a term.

Install it with the `[registry]` extra, which adds `pyyaml` and
`jsonschema`:

```
pip install "q8020-cfd-metautil[registry] @ git+https://github.com/Q8020-CFD/q8020-cfd-metautil@main"
```

Then, from a registry's root:

```
q8020-reg check [DIR]    check the registry at DIR, default .
q8020-reg write [DIR]    rewrite vocabulary.md, then check
```

`python -m q8020_cfd_metautil.result_reg` runs the same command. `check`
prints `ERROR` and `WARN` lines and a summary, and exits 1 on any error.

**Which rules.** The checker reads the registry card's `registry`:

- `"0.1"`, `"0.2"` or `"0.3"`: 0.3's schemas and checks, with warnings where
  0.4 asks for more;
- `"0.4"`: 0.4's schemas and every 0.4 check. A part card that says
  `part: "0.3"` is accepted, with warnings.

**What it checks.**

- each card against its kind's schema, including the shapes of section 4.1;
- ids against file names, and their uniqueness;
- parts in a folder named for an entry; parents, and no cycles;
- the body headings (R19);
- the length of `description`;
- the defining-card rules and R25 (section 5.4);
- term anchors that collide;
- that `vocabulary.md` is current, and that a 0.4 `registry.md` holds no
  glossary block (a 0.3 registry: that its glossary block is current);
- a warning on `license: none-stated`.

**In CI.** A registry's workflow installs metautil and runs the check on
every push and pull request:

```yaml
      - run: pip install "q8020-cfd-metautil[registry] @ git+https://github.com/Q8020-CFD/q8020-cfd-metautil@main"
      - run: q8020-reg check .
```

CI installs metautil from `main`, unpinned, so every registry checks with
the current validator. A registry keeps no copy of the schemas or the
checker.

## 10. Limits in 0.4

- A locator reads one field: it cannot add fields together, map one value
  to another (`sim` to `simulator`), or read a label that exists only in a
  directory name.
- A run gets one value per term, so a file with one row per variant gives
  one row, chosen by `where`.
- An inherited term cannot be unset; a part that cannot use it just finds
  nothing. Under R25 it cannot be refined either: a narrower meaning needs a
  new name.
- Classical runs have no result kind of their own.
- No persistent identifiers (F1): cards and term URIs are GitHub paths, and
  `doi` waits for DOIs to be minted.
- No index lists the cards (F4), and there is no JSON-LD, FAIR Signposting
  or site. A private registry is readable by its members only.
- Nothing guarantees the metadata outlives the data (A2): GitHub makes no
  preservation promise.
- The card format is this scheme's own, not a domain community standard
  (R1.3). `exact_match` is unused, and there is no SKOS export of the
  vocabulary.
- Provenance is card-level only; RO-Crate per run comes later.
- Term URIs are GitHub anchors. A w3id.org namespace can redirect to them
  later, after which they need not change again.
