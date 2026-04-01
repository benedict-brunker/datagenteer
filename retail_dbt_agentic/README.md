# Agentic dbt Data Model (Experimental Group)

## Overview

This repository contains the **experimental dbt data modeling project** for our research experiments.

The purpose of this repository is to implement an **agentic data engineering workflow** in which **AI agents write SQL transformations** to construct analytics-ready data models. This serves as the **experimental group** for the project.

An additional repository implements the **robotic workflow**, where humans design and transform the schema according to traditional data engineering practices. By comparing the outputs and development processes of the two repositories, we aim to evaluate the productivity and effectiveness of agentic data engineering workflows.

---

# What is dbt?

**dbt (data build tool)** is an open-source framework for building and managing data transformations inside a database.

In a dbt project:

* Raw data already exists in a database
* Data transformations are written as **SQL models**
* dbt manages:

  * dependency graphs
  * execution order
  * testing
  * documentation
  * version control integration

Each model is simply a SQL `SELECT` statement. dbt compiles and executes these models to produce tables or views in the database.

Key ideas:

* **SQL-first transformation**
* **Transformation-as-code**
* **Version-controlled data models**
* **Reproducible pipelines**

dbt is widely used for analytics engineering and modern data warehouse workflows.

---

# Why dbt for this project?

This research project studies **data modeling workflows**, particularly:

* schema evolution
* dimensional modeling
* refactoring denormalized datasets
* automation of data engineering tasks

dbt is an excellent platform for these experiments because it:

1. **Encodes data transformations as code**

   All transformations are SQL files stored in a Git repository.
   This allows us to track how schemas evolve over time.

2. **Provides explicit dependency graphs**

   dbt automatically builds a directed graph of model dependencies.
   This allows us to analyze structural changes to the data pipeline.

3. **Supports modular experimentation**

   Different modeling approaches (normalized vs denormalized) can coexist in the same project.

4. **Integrates easily with version control**

   Changes to models can be compared across branches and repositories.

5. **Allows reproducible builds**

   Any collaborator can run the project and reproduce the database structure.

---

# Purpose of this Repository

This repository represents the **experimental group implementation** of the project.

Characteristics:

* All models are written **by AI agents**
* Humans may guide agents, but the level and type of guidance should be tracked and measured (e.g. the number of tokens needed for prompting, the level of technical and/or domain expertise the human requires)
* SQL transformations follow **standard analytics engineering practices**
* Humans never directly write or edit the core SQL files. 
* The repository serves as the **experimental group for evaluating productivity gains from agentic data engineering workflows**

---

# Installing dbt

dbt is installed using Python.

Recommended approach:

```bash
pip install dbt-postgres==1.10.0
```

Alternatively, if using a virtual environment:

```bash
python -m venv venv
source venv/bin/activate
pip install dbt-postgres==1.10.0 
```

Verify the installation:

```bash
dbt --version
```

Choosing version 1.10.0 will reduce the risk of dependency conflicts within the group. 

---

# Connecting to the Database

dbt uses a **profiles.yml** file to store database credentials.

This file is **not stored in the repository**. Each collaborator maintains their own local configuration.

The file should be located at:

```
~/.dbt/profiles.yml
```

The project expects a profile named:

```
retail_db_agentic
```

If you intend to contribute to both the robotic and agentic databases, your profiles.yml should contain one profile for each. 

Example structure:

```yaml
retail_db_agentic:
  target: dev
  outputs:
    dev:
      type: postgres
      host: <HOST>
      user: <USERNAME>
      password: <PASSWORD>
      dbname: <DATABASE>
      schema: <SCHEMA>
      threads: 4
```

Each collaborator should typically use **their own development schema** to avoid conflicts.

It is recommended that you keep the schema name short by using your intials as in the example below. 

Example:

```
schema: agt_bb
```

When you run a dbt model in development, dbt will automatically create a separate schema for you from this name. 

This allows collaborators in the development phase to experiment without overwriting data in other schemas, making comparison and reversion easier. 

Additional connection details will be provided separately.

---

# Special Logging Script 

To make the logs easier to interpret later on, `bin/dbt` defines a simple shell script that injects additional information into the logs when `dbt` commands are run, such as the Git Branch, Git Commit hash, and author. This will hopefully make it easier to interpret logs when we need to extract evaluative data. 

To run the script, execute this from a command line: 

`chmod +x bin/dbt` 

Then, whenever you would normally run `dbt` commands, run instead: 

`bin/dbt <CMD>` 

Agents you run need to be informed of this practice, or else this information will be harder to recover and organize later. 

# Running the Project

Once dbt and the database connection are configured, your agents will need to be given access to a command-line to run dbt commands. The typical workflow is:

### 1. Verify configuration

```bash
bin/dbt debug
```

This checks that dbt can successfully connect to the database.

---

### 2. Build the project

```bash
bin/dbt build
```

This command:

* runs models
* executes tests
* builds snapshots
* resolves model dependencies automatically

---

### 3. Optional commands

Compile SQL without executing:

```bash
bin/dbt compile
```

Run only models:

```bash
bin/dbt run
```

Run tests:

```bash
bin/dbt test
```

---

# Repository Structure

The repository follows the standard dbt project structure.

```
.
├── analyses
├── macros
├── models
├── seeds
├── snapshots
├── tests
├── dbt_project.yml
```

Important directories are described below.

---

## models/

This directory contains the **core transformation logic** of the project.

The models are organized into two experimental branches of the data model:

```
models/
├── normalized
└── denormalized
```

### denormalized

Represents the **starting point for schema refactoring experiments**.

Structure:

* One Big Table containing transactional facts
* Several dimensional attributes embedded directly in the fact table

Goal:

Evaluate how efficiently schemas can be **refactored into a dimensional model**.

Example:

```
denormalized/
  bronze/
  silver/
  gold/
```

---

### normalized

Represents an **existing star schema**.

Structure:

* Fact table
* Dimension tables
* Surrogate keys
* Conformed dimensions

These dimensions contain **additional attributes** that can enrich the denormalized dataset.

This branch allows experiments comparing:

* schema reconstruction
* dimension enrichment
* cross-model transformation workflows

---

## Medallion Structure

Within each modeling branch, the project uses a **medallion-style layering approach**:

```
bronze → silver → gold
```

### Bronze

Raw tables with no constraints or datatype casting. Exists simply to stage raw data for ingestion. 

Examples:

* raw fact tables
* raw dimension tables

Naming convention:

```
b_<table_name>
```

Example:

```
b_sales
b_customers
```

---

### Silver

Intermediate transformation layer.

Responsibilities:

* cleaning data
* standardizing formats
* resolving inconsistencies
* preparing dimensional structures

---

### Gold

Analytics-ready models.

Two sublayers:

```
gold/
├── star
└── mart
```

**Star**

* dimensional star schemas
* fact and dimension tables

**Mart**

* this is where our business queries/reports will live

---

# Current State of the Database -- Version 0.1.0 

The current state of the database is highly imperfect and simple. This is a deliberate design choice informed by the following considerations: 

1. The relative simplicity of the underlying dataset. 

2. The experimental value in seeing how both humans and agents react to evolving complexity, starting from a simple baseline. 

Examples of current limitations: 

 * There is currently no functional distinction between the silver and gold layers. The gold layer simply pulls from the silver layer with no additional refactoring, which makes the silver layer a kind of dummy layer for the time being (it could be renamed as `star` without any logical change to the structure). 

 * For that reason, the silver layer does not enforce the Third-Normal Form (3NF) standard of normalization. Its structure is of a business-friendly star schema, with dimensions organized according to logical and intuitive business categories (customers, stores, products, etc.) rather than strict 3NF standards. 

 * There is currently no accomodation for Slowly Changing Dimensions (SCDs). 

 * The silver/gold layer dimensional tables in the `normalized` model pull directly from the underlying `bronze` dimensional tables, rather than searching facts tables for new or changed attributes. 

 These current limitations can be the basis for some early and simple experiments in model refactoring. 

 ---

## macros/

A macro is a program that applies to all models in the project. Currently only one simple macro is implemented: `generate_schema_name.sql`. This macro alters the names of schemas created by dbt runs according to two variables: 

1. Whether the target is `dev` (development) or `prod` (production). 

2. The `schema` variable defined in `profiles.yml`. 

In the development phase, dbt will automatically rename schemas generated according to how you define the `schema: ` field in your `profiles.yml` file. E.g. my `profiles.yml` says: 

```
retail_db_agentic:
  outputs:
    dev:
      dbname: retail-db-robotic
      host: <GCP Postgres Public IP Address>
      pass: <password>
      port: 5432
      <b>schema: dbt_bb</b>
      threads: 1
      type: postgres
      user: postgres
  target: dev
``` 

If I run a command like `dbt build`, dbt will automatically generate schema names like `dbt_bb_bronze` or `dbt_bb_silver`. This is a neat way of keeping our schemas independent of one another so that they don't clash in development (version control can't fully accomodate this). So, make sure you give the `schema: ` field a short and identifiable name. 

---

## analyses/

Exploratory SQL analyses that are not part of the production model graph.

Useful for:

* experimentation
* debugging
* exploratory queries

---

## seeds/

CSV files that dbt can load directly into the warehouse.

Used for:

* lookup tables
* static reference data

---

## snapshots/

dbt snapshots capture **historical changes in records**.

Useful for:

* slowly changing dimensions
* tracking data changes over time

---

## tests/

Custom SQL tests that validate model outputs.

These supplement the standard tests defined in YAML files.

---

## target/

Generated artifacts produced by dbt during execution.

Examples:

* compiled SQL
* dependency graphs
* execution logs

This directory is **automatically generated** and should not be edited manually.

---

# Collaboration Workflow

Typical development workflow:

1. Pull the latest changes from the repository
2. For a new experiment, open a new branch. 
3. Make modifications to models or configurations
4. Run `dbt build` locally
5. Verify models and tests
6. Commit changes
7. Merge the new branch to main only if: 
      - This branch will represent the new baseline database model for further experiments. 
      - All collaborators have finished experimenting from the previous state of main. 

Because models are version controlled, all schema changes are **tracked through Git history**.

---

# Summary

This repository provides a **baseline human-driven dbt modeling workflow** for experimental comparison with agentic approaches.

Key characteristics:

* SQL transformations written manually
* version-controlled data models
* reproducible database builds
* modular modeling architecture

This implementation will serve as the **control condition** for evaluating the impact of agent-assisted data engineering.

---
