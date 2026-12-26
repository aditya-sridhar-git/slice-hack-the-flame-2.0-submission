from engine.rank import keyword_rank, merge, vector_rank


def test_exact_lot_number_is_found_by_keyword():
    texts = [f"Lot BW-{i} malt extract information" for i in range(4100, 4140)]
    assert keyword_rank("was lot BW-4127 recalled", texts)[0] == 27


def test_paraphrase_is_found_by_vector():
    assert vector_rank([1.0, 0.1], {0: [0.0, 1.0], 1: [1.0, 0.0], 2: [-1.0, 0.0]}) == [1, 0, 2]


def test_merge_beats_either_list_alone():
    scores = merge([0, 1, 2], [3, 1, 4])
    assert max(scores, key=scores.get) == 1


def test_awkward_queries_do_not_break_the_index():
    assert keyword_rank('"AND" (x* NEAR ^', ["near and y"]) == [0]
    assert keyword_rank("the of", ["text"]) == [] and vector_rank([1.0], {}) == []


def test_words_that_stand_together_beat_the_same_words_apart():
    texts = ["The main hall opens early and the conference has papers on many main topics.", "We accepted 1700 papers at the main conference this year after long review work."]
    assert keyword_rank("papers accepted at the main conference", texts)[0] == 1
