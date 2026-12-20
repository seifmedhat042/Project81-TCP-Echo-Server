BINARY := server

.PHONY: all build test run clean

all: build

build:
	go build -o $(BINARY) ./src

test: build
	go test ./...
	python3 tests/test_server.py
	python3 tests/test_gui.py

run: build
	./$(BINARY)

clean:
	rm -f $(BINARY) server.exe
