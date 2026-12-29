"""Check the published CRC MATLAB table locally without exporting per-specimen data.

Run python tools/validate_orion.py path/to/matlab-sumAllsample-20220710.mat
Requires h5py in the source environment. The MAT file is not bundled.
"""
from pathlib import Path
from hashlib import sha256
import sys
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from immunoscore import score, ORION

DIGEST = "015b24fd43d4abbe48551649b2c211116f32f72247059eb825d8edc081e91676"
MODELS = {
    'IFM1': ('ImmunoScore', ['norm_CD3R1','norm_CD8R1','norm_CD3R2','norm_CD8R2']),
    'IFM2': ('ImmunoScorePlus', ['norm_SMAR1','norm_CD45R2','norm_PD_L1R2','norm_CD4R2'])
}


def validate(get):
    for model, (name, fields) in MODELS.items():
        x = np.column_stack([get(c) for c in fields])
        ref = get(name)
        if x.shape != (40,4) or ref.shape != (40,):
            raise ValueError("Unexpected dimensions.")
        cuts = np.median(x,axis=0).tolist()
        np.testing.assert_allclose(cuts, ORION[model], rtol=0, atol=1e-15)
        predicted = [score(row, ORION[model])[1] for row in x.tolist()]
        np.testing.assert_array_equal(predicted, ref)
        print(model, "40/40 scores match. Counts 0 to 4", np.bincount(predicted, minlength=5))


def main(path):
    import h5py
    if sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Use the original 20220710 Orion CRC file.")
    with h5py.File(path) as f:
        # Reference offsets are specific to the exact MATLAB file above.
        names = [f[r][()].tobytes().decode("utf-16le") for r in f["#refs#/jm"][()].ravel()]
        variables = dict(zip(names, f["#refs#/h"][()].ravel(), strict=True))
        validate(lambda key:f[variables[key]][()].ravel())


if __name__=="__main__":
    main(Path(sys.argv[1]))
