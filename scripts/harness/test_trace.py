from trace import Trace, assert_invariants
import json

def happy():
    t = Trace("TrendForce#a17", "Find employee IDs of QA specialists...", "person")
    s0 = t.emit("scope", slots={"product":"TrendForce","role":"QA Specialist"},
                unresolved=[], vocab_misses=[], required_relation="IN_RELEASE")
    s1 = t.emit("seed", source_seqs=[s0], nodes=[{"id":4000027,"label":"Product"}],
                actor_closure={"member_of":17,"union":23})
    s2 = t.emit("traverse", source_seqs=[s1],
                cypher="CALL algo.MSpaths({...}) YIELD path RETURN path",
                bound="actor_closure", hops_used=3, paths_returned=412,
                artifacts=2, artifact_ids=[10021144, 10021702])
    s3 = t.emit("filter", source_seqs=[s2], predicates={"release":"previous"}, kept=2, dropped=55)
    t.emit("answer", source_seqs=[s3], mode="graph", llm_calls=0, cost_usd=0.0,
           result=["eid_f944b0ee","eid_4f731d34"],
           evidence={"eid_f944b0ee":[10021144,10021702],"eid_4f731d34":[10021144]})
    return t.finish(answer=["eid_f944b0ee","eid_4f731d34"])

def abstain():
    t = Trace("TrendForce#u3", "changes suggested by Technical Architect...", "content")
    s0 = t.emit("scope", slots={"product":"TrendForce","role":"Technical Architect"},
                required_relation="COMMENTED_ON")
    s1 = t.emit("seed", source_seqs=[s0], nodes=[{"id":4000027}])
    s2 = t.emit("traverse", source_seqs=[s1], cypher="CALL algo.MSpaths({...}) YIELD path RETURN path",
                bound="actor_closure", hops_used=3, paths_returned=0, artifacts=0, artifact_ids=[])
    t.emit("abstain", source_seqs=[s2], paths_found=0, reason_code="structural_absence",
           missing_relation="COMMENTED_ON", probe={"bound":"actor_closure","max_len":3},
           cypher="CALL algo.MSpaths({...}) YIELD path RETURN path",
           statement="No COMMENTED_ON edge exists...")
    return t.finish(answer=None, abstain_reason={"code":"structural_absence"})

def cost():
    t = Trace("X#c1","q","content")
    s0=t.emit("scope", required_relation="R"); s1=t.emit("seed",source_seqs=[s0])
    s2=t.emit("traverse",source_seqs=[s1],cypher="C",artifact_ids=[1])
    s3=t.emit("filter",source_seqs=[s2])
    a=t.emit("answer",source_seqs=[s3],mode="llm",llm_calls=1,cost_usd=0.004712,
             result="prose", evidence={"prose":[1]})
    t.emit("verify",source_seqs=[a],model="MiniCheck-Flan-T5-L",llm_calls=0,cost_usd=0.0)
    return t.finish(answer="prose")

ok = happy(); print("happy path      :", json.dumps(ok["answer"]), "| cost", ok["cost_usd"], "| recs", len(ok["records"]))
ab = abstain(); print("abstain path    : abstained =", ab["abstained"], "| reason", ab["abstain_reason"]["code"])
c  = cost();    print("content path    : llm_calls", c["llm_calls"], "| cost_usd", c["cost_usd"])

# --- negative tests: every invariant must actually fire ---
fails = 0
def must_raise(name, fn):
    global fails
    try: fn(); print(f"  !! {name}: DID NOT RAISE"); fails += 1
    except (AssertionError, ValueError) as e: print(f"  ok {name}: {type(e).__name__}: {str(e)[:64]}")

print("negative tests:")
def bad_backref():
    t=Trace("a","q","person"); t.emit("scope", source_seqs=[5])
def bad_stage():
    t=Trace("a","q","person"); t.emit("frobnicate", x=1)
def unlogged_answer():
    t=Trace("a","q","person"); s0=t.emit("scope"); s1=t.emit("seed",source_seqs=[s0])
    s2=t.emit("traverse",source_seqs=[s1],cypher="C",artifact_ids=[1])
    t.emit("answer",source_seqs=[s2],result=["eid_x"],evidence={})
    t.finish(answer=["eid_x"])
def phantom_evidence():
    t=Trace("a","q","person"); s0=t.emit("scope"); s1=t.emit("seed",source_seqs=[s0])
    s2=t.emit("traverse",source_seqs=[s1],cypher="C",artifact_ids=[1])
    t.emit("answer",source_seqs=[s2],result=["eid_x"],evidence={"eid_x":[999]})
    t.finish(answer=["eid_x"])
def no_cypher():
    t=Trace("a","q","person"); s0=t.emit("scope"); t.emit("traverse",source_seqs=[s0],artifact_ids=[])
    t.finish()
def unserialisable():
    t=Trace("a","q","person"); t.emit("scope", blob=object())
def known_stage_ok():
    t=Trace("a","q","person"); t.emit("frobnicate", ignorable=True, x=1); t.finish()

must_raise("I3 back-reference    ", bad_backref)
must_raise("unknown stage        ", bad_stage)
must_raise("I2 answer unlogged   ", unlogged_answer)
must_raise("I2 phantom evidence  ", phantom_evidence)
must_raise("I4 missing cypher    ", no_cypher)
def bad_cost_sum():
    t=Trace("a","q","person"); s0=t.emit("scope"); t.emit("traverse",source_seqs=[s0],cypher="C",artifact_ids=[])
    out=t.finish(); out["cost_usd"]=1.23; assert_invariants(out)
must_raise("lossless-JSON gate   ", unserialisable)
must_raise("I5 cost sum mismatch ", bad_cost_sum)
known_stage_ok(); print("  ok ignorable escape hatch accepted")
print("\nFAILURES:", fails)
raise SystemExit(1 if fails else 0)
