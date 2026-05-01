# TODO 

> This document contains thoughts about problems and next steps. You may add your own TODOs here if I approve them. Once a TODO is completed, you should prompt me to remove it from this file. 

## High Priority 

### ID8: Missing Interdimensional FK 

This can be automated to some extent. For each experiment, the experimental designer should know the potential interdimensional joins available. For Experiment 0, the joins are: 

`stores`-store_manager->`salespersons`

`campaigns`-start_date->`dates` 

`campaigns`-end_date->`dates` 

A join is blocked if a refactoring leads to information loss. Merged tables that should have been possible is either now: 

 1. impossible 

        OR 

 2. rows get lost because a bad join attribute is chosen. 

For case 2 above, an example might be substituting the store manager's name for their `salesperson_sk`. If there are two store managers with the same name e.g., a join would lose information relative to using a key. 

Think about ways to (semi-)automate this; how do we highlight signals for evaluators? 


### Further Automation Possibilities 

Low-hanging fruit has been automated. Are there other possibilities for automation? Explore and plan. 

### (P->H) Semi-Automatable Checks 

We have now implemented v0 of the programmatically automatable evaluation checks. We will be moving on now to the semi-automatable P->H checks. These are checks for which a program can highlight strong signals, while leaving 

###  Terminal Output 

When `run_checks.py` is run, the results of each check are printed, but I need more context to understand how each determination is made. Enrich the terminal output with print statements that explain how these determinations are made. Focus on high-signal and avoid overwhelming terminal with noise. Print incrementally rather than dumping at program end. 


## Medium Priority 

At some point, we will need to merge this branch with main. Consider what we can pull and merge from main without destabilizing our current structure too much. We need to catch up with main before we can commit over it. 

## Low Priority  

We should move in the direction of better integrating the whole codebase into a single package: `datagenteer`. Familiarize yourself with what my collaborators have been doing in other folders. Come up with strategies for integrating what we have into a package. Harmonize dependencies. Design unit tests to ensure collaborators' work isn't broken by refactoring. 

