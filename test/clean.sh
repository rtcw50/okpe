#! /bin/bash

DIRS=(generic spi uart jtag i2c)

for dir in ${DIRS[@]}; do
    pushd $dir
    rm *.vcd 
    popd
done
