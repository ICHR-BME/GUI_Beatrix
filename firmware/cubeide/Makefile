# Compila el proyecto fuera de CubeIDE (lo usa CI). En CubeIDE: Project > Build.
#   make            -> build/beatrix.elf / .bin
# Requiere arm-none-eabi-gcc en el PATH.
PREFIX ?= arm-none-eabi-
CC := $(PREFIX)gcc
OBJCOPY := $(PREFIX)objcopy
SIZE := $(PREFIX)size
MCU := -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard
DEFS := -DUSE_HAL_DRIVER -DSTM32F446xx
# make LINK=usb  -> la GUI habla por el cable USB (ST-Link, USART2) en vez del HC-05
ifeq ($(LINK),usb)
DEFS += -DBEATRIX_LINK_USB
endif
INC := -ICore/Inc -IDrivers/STM32F4xx_HAL_Driver/Inc -IDrivers/STM32F4xx_HAL_Driver/Inc/Legacy \
       -IDrivers/CMSIS/Device/ST/STM32F4xx/Include -IDrivers/CMSIS/Include
CFLAGS := $(MCU) $(DEFS) $(INC) -O2 -g -ffunction-sections -fdata-sections -Wall -Wextra
LDFLAGS := $(MCU) -TSTM32F446RETX_FLASH.ld --specs=nano.specs --specs=nosys.specs -Wl,--gc-sections -Wl,-Map=build/beatrix.map
APP := $(wildcard Core/Src/*.c)
HAL := $(wildcard Drivers/STM32F4xx_HAL_Driver/Src/*.c)
OBJ := $(patsubst %.c,build/%.o,$(APP) $(HAL)) build/startup.o

all: build/beatrix.bin
build/Drivers/%.o: Drivers/%.c
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) -w -c $< -o $@
build/Core/%.o: Core/%.c
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) -Werror -c $< -o $@
build/startup.o: Core/Startup/startup_stm32f446retx.s
	@mkdir -p build
	$(CC) $(MCU) -c $< -o $@
build/beatrix.elf: $(OBJ)
	$(CC) $(LDFLAGS) $^ -lm -o $@
	$(SIZE) $@
build/beatrix.bin: build/beatrix.elf
	$(OBJCOPY) -O binary $< $@
clean:
	rm -rf build
.PHONY: all clean
