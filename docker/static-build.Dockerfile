# Build cir2c against the static LLVM already installed in the base image
# (/opt/cir) and export self-contained binaries. The base image
# (docker/llvm.Dockerfile) builds LLVM as static archives, so clang, cir-opt,
# clang++ and cir2c are all statically linked against LLVM out of the box —
# there is no LLVM rebuild here, which makes this image cheap to produce.
ARG LLVM_IMAGE=ghcr.io/ftsrg/cir2c-llvm:latest
FROM ${LLVM_IMAGE} AS builder

ARG DEBIAN_FRONTEND=noninteractive

WORKDIR /app

COPY CMakeLists.txt /app/CMakeLists.txt
COPY cmake /app/cmake
COPY src /app/src
# CMakeLists.txt also defines cir-merge, so the configure step needs its source.
COPY tools /app/tools
# .git is only read by cmake/GenerateVersion.cmake, to stamp the binary with the
# commit it was built from.
COPY .git /app/.git

# cir2c links against the static LLVM/MLIR/CIR archives under /opt/cir.
# -static-libgcc/-static-libstdc++ removes the C++ runtime dynamic dependency, so
# the resulting binary only depends on libc.
RUN cmake -S /app -B /app/build \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_C_COMPILER=clang \
        -DCMAKE_CXX_COMPILER=clang++ \
        -DCMAKE_EXE_LINKER_FLAGS="-static-libgcc -static-libstdc++" \
        -DCIR2C_LLVM_PREFIX=/opt/cir && \
    cmake --build /app/build --target cir2c cir-merge -j$(nproc)

# Stage the exported artifacts under /export/ as an install prefix, the layout
# that scripts/cir-toolchain.sh expects: the binaries in bin/, libc++ in
# include/c++/v1 and lib/. clang is shipped as the versioned binary (clang-NN)
# resolved to bin/clang. Its resource headers go to lib/clang/NN, where clang
# looks for them relative to its own directory (bin/../lib/clang/NN).
RUN mkdir -p /export/bin /export/lib /export/include && \
    CLANG_BIN="$(find /opt/cir/bin -maxdepth 1 -type f \( -name 'clang-[0-9]*' -o -name clang \) | sort -V | tail -n 1)" && \
    cp -L "$CLANG_BIN"          /export/bin/clang && \
    cp -L /opt/cir/bin/cir-opt  /export/bin/cir-opt && \
    cp -L /opt/cir/bin/clang++  /export/bin/clang++ && \
    cp /app/build/cir2c         /export/bin/cir2c && \
    cp /app/build/cir-merge     /export/bin/cir-merge && \
    cp -rL /opt/cir/lib/clang   /export/lib/clang && \
    cp /opt/cir/LICENSE.LLVM    /export/LICENSE.LLVM && \
    cp /opt/cir/llvm-version.txt /export/llvm-version.txt && \
    cp -rL /opt/cir/include/c++         /export/include/c++ && \
    cp -L /opt/cir/include/unwind.h     /export/include/ && \
    cp -L /opt/cir/include/__libunwind_config.h /export/include/ && \
    cp -L /opt/cir/lib/libc++.a         /export/lib/ && \
    cp -L /opt/cir/lib/libc++abi.a      /export/lib/ && \
    cp -L /opt/cir/lib/libunwind.a      /export/lib/ && \
    strip /export/bin/clang /export/bin/cir2c /export/bin/cir-merge

RUN echo "=== clang ===" && /export/bin/clang --version && \
    printf "\n=== cir2c ===\n" && /export/bin/cir2c --version

# Export only the (statically linked) binaries and the headers.
FROM scratch AS export
COPY --from=builder /export /

# Runtime stage for a quick smoke-test.
FROM ${LLVM_IMAGE} AS runtime
COPY --from=builder /export/bin/clang  /usr/local/bin/clang
COPY --from=builder /export/bin/cir2c  /usr/local/bin/cir2c
RUN clang --version && cir2c --version
CMD ["/bin/bash"]
