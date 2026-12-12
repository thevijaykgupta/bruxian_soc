# upstream/ — third-party repositories, unmodified

`1024-HDC/` is the extraction of the supplied `1024-HDC-main.zip` (the ZIP itself is untouched in the parent
folder). The other seven are shallow clones. Commits, licences, test results and reuse decisions:
[../REPOSITORY_INVENTORY.md](../REPOSITORY_INVENTORY.md). Nothing in here is edited; tests run on copies in `build/`.

Re-create the clones:
    for r in lkorczowski/Tinnitus-n-Sleep RoMartino/AXI-HDC-Accelerator mihelog/HDC_hardware \
             abbas-rahimi/HDC-EMG sequint/nano_hamming rayogunjimi/FPGA-HDC m-spr/RCEHDC; do
        git clone --depth 1 https://github.com/$r.git; done
