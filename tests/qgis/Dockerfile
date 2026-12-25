# QGIS 4 images have the pdal:* algorithms but not pdal_wrench, the program they
# run: build it. QGIS 3 images have neither, run.py uses them as they are.
ARG QGIS_VERSION=4.4

FROM mambaorg/micromamba:2.10.0-debian12-slim AS wrench
USER root
RUN micromamba create -y -p /opt/pdal -c conda-forge \
    pdal libgdal-core libzip cmake ninja cxx-compiler git
# v1.5.1 (pragma: allowlist nextsecret)
ARG WRENCH_COMMIT=d70f05a7b0fb99c87380b967936d845baf825ff9
RUN git=/opt/pdal/bin/git \
    && $git init -q /wrench && cd /wrench \
    && $git fetch -q --depth 1 https://github.com/PDAL/wrench.git "$WRENCH_COMMIT" \
    && $git checkout -q FETCH_HEAD \
    && micromamba run -p /opt/pdal cmake -G Ninja -S . -B build \
        -DCMAKE_BUILD_TYPE=Release -DPEDANTIC=OFF \
        -DCMAKE_PREFIX_PATH=/opt/pdal -DCMAKE_INSTALL_PREFIX=/opt/pdal \
        -DCMAKE_INSTALL_RPATH=/opt/pdal/lib \
    && micromamba run -p /opt/pdal cmake --build build --target install
# Only the program and the libraries it needs
RUN mkdir -p /out/bin /out/lib /out/share \
    && cp /opt/pdal/bin/pdal_wrench /out/bin/ \
    && ldd /opt/pdal/bin/pdal_wrench | awk '$3 ~ "^/opt/pdal" {print $3}' \
        | xargs -I{} cp -L {} /out/lib/ \
    && cp -r /opt/pdal/share/proj /opt/pdal/share/gdal /out/share/

FROM qgis/qgis:${QGIS_VERSION}
COPY --from=wrench /out /opt/pdal
ENV QGIS_WRENCH_EXECUTABLE=/opt/pdal/bin/pdal_wrench
RUN "$QGIS_WRENCH_EXECUTABLE" --help > /dev/null
