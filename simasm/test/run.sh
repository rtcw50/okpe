#! /bin/bash

DIRS=(generic spi uart jtag i2c asm)

for dir in ${DIRS[@]}; do
    pushd $dir
    pytest
    popd
done
