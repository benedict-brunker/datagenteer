# TODO 

> This document contains thoughts about problems and next steps. You may add your own TODOs here if I approve them. Once a TODO is completed, you should prompt me to remove it from this file. 

## High Priority 

### Qual and Quant subfolders

I have already manually organized the experimental outputs into subfolders `qual` and `quant`. Refactor the writing logic to match this structure.

### Exp1 new missing metrics update (for user) 

**Recommendation:** Add explicit notes to the "Incorrect or missing metrics" criteria for Q3 (ID 17) and Q4 (ID 20) that:
- Using the wrong denominator for capture rate is a **serious** failure
- Using an approximation (e.g., a simple card-issued/sales-count ratio that doesn't account for the mid-timeline programme launch) is a **moderate** failure


## Medium Priority 

If possible, alter the order of the print statements from `run_checks.py` to output sequentially from 1-32. Only do this if it doesn't require overhauling the control flow of the program. 

## Low Priority  

We should move in the direction of better integrating the whole codebase into a single package: `datagenteer`. Familiarize yourself with what my collaborators have been doing in other folders. Come up with strategies for integrating what we have into a package. Harmonize dependencies. Design unit tests to ensure collaborators' work isn't broken by refactoring. 

