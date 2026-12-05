"""Labelled eval set: gold triples (head_id, relation, tail_id) that a correct answer must surface."""
P = "POL:PA-ANTICOAG-01"
D = [
 # ---- single-hop SOP lookups
 ("S1", 1, "Which policy requires prior authorization for Eliquis?", [("DRUG:apixaban", "REQUIRES_PRIOR_AUTH", P)]),
 ("S2", 1, "Is Glucophage contraindicated in severe renal impairment?", [("DRUG:metformin", "CONTRAINDICATED_IN", "COND:ckd_stage_4")]),
 ("S3", 1, "Which enzyme metabolizes Coumadin?", [("DRUG:warfarin", "METABOLIZED_BY", "ENZ:CYP2C9")]),
 ("S4", 1, "What does the HIPAA minimum necessary standard mandate?", [("POL:HIPAA-MN", "MANDATES", "ENT:disclosure_of_the_minimum_phi_required_for_the_stated_purpos")]),
 ("S5", 1, "What does the DISHA consent requirement mandate?", [("POL:DISHA-CONSENT", "MANDATES", "ENT:explicit_patient_consent_before_sharing_digital_health_data")]),
 ("S6", 1, "Which formulary tier covers apixaban?", [("DRUG:apixaban", "COVERED_UNDER", "POL:FORM-T3")]),
 ("S7", 1, "What does renal dosing policy RD-07 apply to?", [("POL:RD-07", "APPLIES_TO", "COND:ckd_stage_4")]),
 ("S8", 1, "What is Zocor indicated for?", [("DRUG:simvastatin", "INDICATED_FOR", "COND:hld")]),
 # ---- 2-hop
 ("H1", 2, "Why does Diflucan raise bleeding risk in patients on Coumadin?", [("DRUG:fluconazole", "INHIBITS", "ENZ:CYP2C9"), ("DRUG:warfarin", "METABOLIZED_BY", "ENZ:CYP2C9")]),
 ("H2", 2, "Why is Clarithromycin unsafe with Zocor?", [("DRUG:clarithromycin", "INHIBITS", "ENZ:CYP3A4"), ("DRUG:simvastatin", "METABOLIZED_BY", "ENZ:CYP3A4")]),
 ("H3", 2, "Why is Plavix with Prilosec a concern?", [("DRUG:omeprazole", "INHIBITS", "ENZ:CYP2C19"), ("DRUG:clopidogrel", "METABOLIZED_BY", "ENZ:CYP2C19")]),
 ("H4", 2, "What must be documented before Eliquis prior authorization is approved?", [("DRUG:apixaban", "REQUIRES_PRIOR_AUTH", P), (P, "MANDATES", "ENT:documented_inr_instability_on_warfarin_before_approval")]),
 ("H5", 2, "What must be documented before Plavix prior authorization approval?", [("DRUG:clopidogrel", "REQUIRES_PRIOR_AUTH", "POL:PA-ANTIPLT-03"), ("POL:PA-ANTIPLT-03", "MANDATES", "ENT:a_documented_ppi_interaction_review_before_approval")]),
 ("H6", 2, "Does renal dosing policy RD-07 cover Eliquis in CKD stage 4?", [("DRUG:apixaban", "REQUIRES_DOSE_ADJUSTMENT_IN", "COND:ckd_stage_4"), ("POL:RD-07", "APPLIES_TO", "COND:ckd_stage_4")]),
 ("H7", 2, "Eliquis step therapy requires which drug and what is Eliquis indicated for?", [("DRUG:apixaban", "STEP_THERAPY_BEFORE", "DRUG:warfarin"), ("DRUG:apixaban", "INDICATED_FOR", "COND:afib")]),
 ("H8", 2, "Which formulary tier covers Eliquis and which policy requires its prior authorization?", [("DRUG:apixaban", "COVERED_UNDER", "POL:FORM-T3"), ("DRUG:apixaban", "REQUIRES_PRIOR_AUTH", P)]),
 # ---- 3-hop
 ("T1", 3, "A CKD stage 4 patient needs Eliquis: what dose adjustment, prior authorization policy and step therapy apply?", [("DRUG:apixaban", "REQUIRES_DOSE_ADJUSTMENT_IN", "COND:ckd_stage_4"), ("DRUG:apixaban", "REQUIRES_PRIOR_AUTH", P), ("DRUG:apixaban", "STEP_THERAPY_BEFORE", "DRUG:warfarin")]),
 ("T2", 3, "Coumadin plus Diflucan in CKD stage 4: what is the mechanism and does warfarin need dose adjustment?", [("DRUG:fluconazole", "INHIBITS", "ENZ:CYP2C9"), ("DRUG:warfarin", "METABOLIZED_BY", "ENZ:CYP2C9"), ("DRUG:warfarin", "REQUIRES_DOSE_ADJUSTMENT_IN", "COND:ckd_stage_4")]),
 ("T3", 3, "Clarithromycin with Zocor in CKD stage 4: what is the mechanism and the renal contraindication?", [("DRUG:clarithromycin", "INHIBITS", "ENZ:CYP3A4"), ("DRUG:simvastatin", "METABOLIZED_BY", "ENZ:CYP3A4"), ("DRUG:simvastatin", "CONTRAINDICATED_IN", "COND:ckd_stage_4")]),
 ("T4", 3, "Plavix and Prilosec: what is the mechanism and what does the clopidogrel prior authorization policy mandate?", [("DRUG:omeprazole", "INHIBITS", "ENZ:CYP2C19"), ("DRUG:clopidogrel", "METABOLIZED_BY", "ENZ:CYP2C19"), ("DRUG:clopidogrel", "REQUIRES_PRIOR_AUTH", "POL:PA-ANTIPLT-03"), ("POL:PA-ANTIPLT-03", "MANDATES", "ENT:a_documented_ppi_interaction_review_before_approval")]),
 ("T5", 3, "Is Glucophage allowed in CKD stage 4, and what does step therapy policy ST-03 mandate for type 2 diabetes?", [("DRUG:metformin", "CONTRAINDICATED_IN", "COND:ckd_stage_4"), ("POL:ST-03", "APPLIES_TO", "COND:t2dm")]),
 ("T6", 3, "Compare Eliquis and Coumadin for atrial fibrillation: formulary tiers and prior authorization.", [("DRUG:apixaban", "COVERED_UNDER", "POL:FORM-T3"), ("DRUG:warfarin", "COVERED_UNDER", "POL:FORM-T1"), ("DRUG:apixaban", "REQUIRES_PRIOR_AUTH", P)]),
]
