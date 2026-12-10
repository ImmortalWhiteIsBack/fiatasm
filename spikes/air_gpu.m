// Dispatch the AIR vector-add fixture on the default Metal device.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <stdio.h>
#include <string.h>

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc != 2) return 2;
        id<MTLDevice> gpu = MTLCreateSystemDefaultDevice();
        if (!gpu) {
            fputs("AIR: no Metal device available\n", stderr);
            return 1;
        }
        NSError *error = nil;
        NSURL *url = [NSURL fileURLWithPath:@(argv[1])];
        id<MTLLibrary> library = [gpu newLibraryWithURL:url error:&error];
        if (!library) {
            NSLog(@"AIR library load failed: %@", error);
            return 1;
        }
        id<MTLFunction> function = [library newFunctionWithName:@"vector_add"];
        if (!function) {
            fputs("AIR: missing vector_add entry\n", stderr);
            return 1;
        }
        id<MTLComputePipelineState> pipeline =
            [gpu newComputePipelineStateWithFunction:function error:&error];
        if (!pipeline) {
            NSLog(@"AIR compute pipeline failed: %@", error);
            return 1;
        }

        const float left[] = {1.0f, -2.5f, 9.0f, 0.5f};
        const float right[] = {12.0f, 1.5f, -6.0f, 0.25f};
        const float expected[] = {13.0f, -1.0f, 3.0f, 0.75f};
        id<MTLBuffer> a = [gpu newBufferWithBytes:left length:sizeof left options:MTLResourceStorageModeShared];
        id<MTLBuffer> b = [gpu newBufferWithBytes:right length:sizeof right options:MTLResourceStorageModeShared];
        id<MTLBuffer> output = [gpu newBufferWithLength:sizeof expected options:MTLResourceStorageModeShared];
        id<MTLCommandQueue> queue = [gpu newCommandQueue];
        id<MTLCommandBuffer> command = [queue commandBuffer];
        id<MTLComputeCommandEncoder> encoder = [command computeCommandEncoder];
        if (!a || !b || !output || !encoder) return 1;

        [encoder setComputePipelineState:pipeline];
        [encoder setBuffer:a offset:0 atIndex:0];
        [encoder setBuffer:b offset:0 atIndex:1];
        [encoder setBuffer:output offset:0 atIndex:2];
        [encoder dispatchThreads:MTLSizeMake(4, 1, 1) threadsPerThreadgroup:MTLSizeMake(4, 1, 1)];
        [encoder endEncoding];
        [command commit];
        [command waitUntilCompleted];
        if (command.status != MTLCommandBufferStatusCompleted) {
            NSLog(@"AIR dispatch failed: %@", command.error);
            return 1;
        }
        if (memcmp(output.contents, expected, sizeof expected)) {
            fputs("AIR: vector_add output differs from the CPU reference\n", stderr);
            return 1;
        }
        printf("AIR: vector_add matches the CPU reference on %s\n", gpu.name.UTF8String);
        return 0;
    }
}
